import { proxyCalculation } from "../../lib/calculation-proxy";

export async function POST(request: Request) {
  return proxyCalculation(request, "/challenge-odds/calculate");
}
