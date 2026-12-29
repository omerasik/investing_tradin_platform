import { NextResponse } from "next/server";

import { loadDashboardConfig, resolveDashboardOperatorToken } from "../../dashboard-config";
import { proxyCalculation } from "../../lib/calculation-proxy";

/** The one server-side door to the campaign routes: the addresses are built here from checked parts, the token stays here. */

const KEY = /^[0-9a-f]{64}$/;
const FILTERS = ["sort", "family", "market", "timeframe", "outcome", "offset", "limit"];
const no = (status: number, code: string) => NextResponse.json({ detail: { code } }, { status });

function address(query: URLSearchParams): string | null {
  const view = query.get("view") ?? "list";
  if (view === "list") return "/research-campaigns";
  const key = query.get("campaign") ?? "";
  if (!KEY.test(key)) return null;
  const base = `/research-campaigns/${key}`;
  if (view === "status") return base;
  if (view === "compare") return `${base}/compare?${new URLSearchParams({ by: query.get("by") ?? "family" })}`;
  if (view === "export") return `${base}/export?${new URLSearchParams({ what: query.get("what") ?? "settings" })}`;
  if (view !== "results") return null;
  const passed = new URLSearchParams();
  for (const name of FILTERS) { const value = query.get(name); if (value) passed.set(name, value); }
  return `${base}/results?${passed}`;
}

export async function GET(request: Request) {
  const path = address(new URL(request.url).searchParams);
  if (!path) return no(400, "refused");
  try {
    const config = loadDashboardConfig(); const token = resolveDashboardOperatorToken(config);
    if (!config.apiBaseUrl || !token) return no(503, "campaigns_not_connected");
    const response = await fetch(`${config.apiBaseUrl}${path}`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
    const headers = new Headers({ "Content-Type": response.headers.get("Content-Type") ?? "application/json" });
    const disposition = response.headers.get("Content-Disposition");
    if (disposition) headers.set("Content-Disposition", disposition);
    return new NextResponse(response.body, { status: response.status, headers });
  } catch { return no(502, ""); }
}

export async function POST(request: Request) {
  const query = new URL(request.url).searchParams;
  const action = query.get("action") ?? ""; const key = query.get("campaign") ?? "";
  if (action === "preview") return proxyCalculation(request, "/research-campaigns/preview", 262_144);
  if (action === "launch") return proxyCalculation(request, "/research-campaigns", 262_144);
  if (!["pause", "resume", "cancel", "verify"].includes(action) || !KEY.test(key)) return no(400, "refused");
  return proxyCalculation(request, `/research-campaigns/${key}/${action}`);
}
