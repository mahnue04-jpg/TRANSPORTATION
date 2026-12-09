import { json, requirePerson } from "../../../../lib/http.js";
import { correctFictionalLeadRecords } from "../../../../lib/pilot-store.js";

/** Correct Jordan Demo / fictional leads mislabeled as genuine. */
export async function POST(request) {
  try {
    const identity = await requirePerson(request);
    const out = await correctFictionalLeadRecords(identity);
    return json(out);
  } catch (error) {
    return json(
      { error: error?.expose ? error.message : "correct_fictional_failed" },
      { status: error?.status || 500 },
    );
  }
}
