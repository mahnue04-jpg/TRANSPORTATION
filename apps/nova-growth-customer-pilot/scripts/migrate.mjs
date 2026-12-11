import { readdir, readFile } from "node:fs/promises";
import pg from "pg";

const url = process.env.DATABASE_URL?.trim() ?? "";
const files = (await readdir("migrations").catch(() => []))
  .filter((f) => f.endsWith(".sql"))
  .sort();
if (url === "" || files.length === 0) {
  console.log("migrate: nothing to do");
  process.exit(0);
}
const client = new pg.Client({
  connectionString: process.env.DATABASE_URL_UNPOOLED?.trim() || url,
});
await client.connect();
try {
  await client.query("set lock_timeout = '60s'");
  await client.query("select pg_advisory_lock(7272741)");
  await client.query(
    "create table if not exists schema_migrations (name text primary key, applied_at timestamptz not null default now())",
  );
  const done = new Set(
    (await client.query("select name from schema_migrations")).rows.map((r) => r.name),
  );
  for (const file of files.filter((f) => !done.has(f))) {
    await client.query("begin");
    try {
      await client.query(await readFile(`migrations/${file}`, "utf8"));
      await client.query("insert into schema_migrations (name) values ($1)", [file]);
      await client.query("commit");
      console.log(`migrate: applied ${file}`);
    } catch (error) {
      await client.query("rollback");
      // Hosted can race-create duplicate active drafts between dedupe and unique index.
      // Collapse again and retry the migration file once.
      const msg = String(error?.message || error);
      if (/ux_pilot_outreach_active_contact|duplicate key|unique/i.test(msg)) {
        console.warn(`migrate: retrying ${file} after outreach dedupe (${msg.slice(0, 160)})`);
        await client.query("begin");
        try {
          await client.query(`
            with ranked as (
              select id,
                     row_number() over (
                       partition by org_id, contact_id
                       order by created_at desc, id desc
                     ) as rn
              from pilot_outreach_drafts
              where status in ('prepared', 'owner_approved_ready_to_send')
            )
            delete from pilot_outreach_drafts d
            using ranked r
            where d.id = r.id and r.rn > 1
          `);
          await client.query(await readFile(`migrations/${file}`, "utf8"));
          await client.query("insert into schema_migrations (name) values ($1)", [file]);
          await client.query("commit");
          console.log(`migrate: applied ${file} (after dedupe retry)`);
          continue;
        } catch (retryError) {
          await client.query("rollback");
          console.error(`migrate: failed ${file} on retry:`, retryError?.message || retryError);
          throw retryError;
        }
      }
      console.error(`migrate: failed ${file}:`, msg);
      throw error;
    }
  }
  console.log("migrate: up to date");
} finally {
  try {
    await client.query("select pg_advisory_unlock(7272741)");
  } catch {
    // ignore unlock errors on disconnect
  }
  await client.end();
}
