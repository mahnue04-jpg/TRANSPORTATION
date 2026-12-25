import { readJson, withIdentity } from "../../../lib/http.js";
import { bookAppointment } from "../../../lib/pilot-store.js";

export async function POST(request) {
  return withIdentity(request, async (identity) => {
    const body = await readJson(request);
    return bookAppointment(identity, {
      contactId: body.contact_id,
      startsAt: body.starts_at,
    });
  });
}
