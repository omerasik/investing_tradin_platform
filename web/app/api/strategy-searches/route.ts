import { proxyCalculation } from "../../lib/calculation-proxy";

/** A report file as text. Quotes and line breaks grow when it is wrapped, so the limit is above that of the file. */
export async function POST(request: Request) {
  return proxyCalculation(request, "/strategy-searches", 3_000_000);
}
