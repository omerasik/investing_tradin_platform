import { NextResponse } from "next/server";

import { loadDashboardConfig, resolveDashboardOperatorToken } from "../../dashboard-config";

const MAX_BODY_CHARS = 2_048;

/** Server-side write boundary to one exact backend path; the token never reaches the browser. */
export async function POST(request: Request) {
  const origin = request.headers.get("origin"); const host = request.headers.get("host");
  let originHost: string | null = null;
  try { originHost = origin ? new URL(origin).host : null; } catch { originHost = null; }
  if (!originHost || !host || originHost !== host) return NextResponse.json({ detail: "Cross-origin price alert write refused." }, { status: 403 });
  try {
    const config = loadDashboardConfig(); const token = resolveDashboardOperatorToken(config);
    if (!config.apiBaseUrl || !token) return NextResponse.json({ detail: "Server-side price alert configuration is unavailable." }, { status: 503 });
    const text = await request.text();
    if (text.length > MAX_BODY_CHARS) return NextResponse.json({ detail: "Request too large." }, { status: 413 });
    const response = await fetch(`${config.apiBaseUrl}/personal-price-alerts`, {
      method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: text, cache: "no-store",
    });
    return new NextResponse(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/json" } });
  } catch { return NextResponse.json({ detail: "Price alert backend is unavailable." }, { status: 502 }); }
}
