import { proxyCalculation } from "../../lib/calculation-proxy";

export async function POST(request: Request) {
  return proxyCalculation(request, "/prop-firm/test", 16_384);
}
