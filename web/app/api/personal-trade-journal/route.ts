import { NextResponse } from "next/server";

import { loadDashboardConfig, resolveDashboardOperatorToken } from "../../dashboard-config";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_BODY_CHARS = 16_384;

/** Server-side boundary: three actions mapped to exact backend paths; the token never reaches the browser. */
export async function POST(request: Request) {
  const origin = request.headers.get("origin"); const host = request.headers.get("host");
  let originHost: string | null = null;
  try { originHost = origin ? new URL(origin).host : null; } catch { originHost = null; }
  if (!originHost || !host || originHost !== host) return NextResponse.json({ detail: "Cross-origin journal write refused." }, { status: 403 });
  try {
    const config = loadDashboardConfig(); const token = resolveDashboardOperatorToken(config);
    if (!config.apiBaseUrl || !token) return NextResponse.json({ detail: "Server-side journal configuration is unavailable." }, { status: 503 });
    const text = await request.text();
    if (text.length > MAX_BODY_CHARS) return NextResponse.json({ detail: "Request too large." }, { status: 413 });
    let body: unknown;
    try { body = JSON.parse(text); } catch { body = null; }
    if (!body || typeof body !== "object" || Array.isArray(body)) return NextResponse.json({ detail: "Invalid journal request." }, { status: 400 });
    const { action, trade_id: tradeId, ...payload } = body as Record<string, unknown>;
    const known = typeof tradeId === "string" && UUID.test(tradeId);
    let route: string;
    if (action === "record" && tradeId === undefined) route = "/personal-trade-journal";
    else if (action === "change" && known) route = `/personal-trade-journal/${tradeId}/revisions`;
    else if (action === "remove" && known) route = `/personal-trade-journal/${tradeId}/void`;
    else return NextResponse.json({ detail: "Invalid journal action." }, { status: 400 });
    const response = await fetch(`${config.apiBaseUrl}${route}`, {
      method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload), cache: "no-store",
    });
    return new NextResponse(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/json" } });
  } catch { return NextResponse.json({ detail: "Journal backend is unavailable." }, { status: 502 }); }
}
