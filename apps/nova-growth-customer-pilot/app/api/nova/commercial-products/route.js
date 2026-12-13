import { listCommercialProducts } from "../../../../lib/commercial-products.js";
import { readJson, withIdentity } from "../../../../lib/http.js";

export async function GET(request) {
  return withIdentity(request, async (_identity, req) => {
    const url = new URL(req.url);
    const limit = url.searchParams.get("limit");
    return listCommercialProducts({ limit });
  });
}

export async function POST(request) {
  return withIdentity(request, async (_identity, req) => {
    const body = await readJson(req);
    return listCommercialProducts({ limit: body.limit });
  });
}
