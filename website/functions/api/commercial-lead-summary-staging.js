// Explicit staging-only route; never selects production customer storage.
import { handleSummary } from "./commercial-lead-summary.js";
export async function onRequest(context){return handleSummary(context,true);}
