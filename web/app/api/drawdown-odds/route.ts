import { proxyCalculation } from "../../lib/calculation-proxy";

export async function POST(request: Request) {
  return proxyCalculation(request, "/drawdown-odds/calculate");
}
