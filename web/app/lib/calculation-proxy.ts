import { NextResponse } from "next/server";

import { loadDashboardConfig, resolveDashboardOperatorToken } from "../dashboard-config";

const MAX_BODY_CHARS = 8_192;

/**
 * Server-side boundary to one exact backend route. It stores nothing itself; the token never reaches the browser.
 * ``backendPath`` is a constant of the calling route, never part of the request.
 */
export async function proxyCalculation(request: Request, backendPath: string, maxChars = MAX_BODY_CHARS) {
  const origin = request.headers.get("origin"); const host = request.headers.get("host");
  let originHost: string | null = null;
  try { originHost = origin ? new URL(origin).host : null; } catch { originHost = null; }
  if (!originHost || !host || originHost !== host) return NextResponse.json({ detail: "Cross-origin request refused." }, { status: 403 });
  try {
    const config = loadDashboardConfig(); const token = resolveDashboardOperatorToken(config);
    if (!config.apiBaseUrl || !token) return NextResponse.json({ detail: "Server-side calculation configuration is unavailable." }, { status: 503 });
    const text = await request.text();
    if (text.length > maxChars) return NextResponse.json({ detail: "Request too large." }, { status: 413 });
    let body: unknown;
    try { body = JSON.parse(text); } catch { body = null; }
    if (!body || typeof body !== "object" || Array.isArray(body)) return NextResponse.json({ detail: "Invalid calculation request." }, { status: 400 });
    const response = await fetch(`${config.apiBaseUrl}${backendPath}`, {
      method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(body), cache: "no-store",
    });
    return new NextResponse(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/json" } });
  } catch { return NextResponse.json({ detail: "The calculation backend is unavailable." }, { status: 502 }); }
}
