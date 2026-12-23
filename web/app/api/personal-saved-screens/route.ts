import { NextResponse } from "next/server";

import { loadDashboardConfig, resolveDashboardOperatorToken } from "../../dashboard-config";

const MAX_BODY_CHARS = 8_192;

/** Server-side boundary: two actions mapped to exact backend paths; the token never reaches the browser. */
export async function POST(request: Request) {
  const origin = request.headers.get("origin"); const host = request.headers.get("host");
  let originHost: string | null = null;
  try { originHost = origin ? new URL(origin).host : null; } catch { originHost = null; }
  if (!originHost || !host || originHost !== host) return NextResponse.json({ detail: "Cross-origin saved screen write refused." }, { status: 403 });
  try {
    const config = loadDashboardConfig(); const token = resolveDashboardOperatorToken(config);
    if (!config.apiBaseUrl || !token) return NextResponse.json({ detail: "Server-side saved screen configuration is unavailable." }, { status: 503 });
    const text = await request.text();
    if (text.length > MAX_BODY_CHARS) return NextResponse.json({ detail: "Request too large." }, { status: 413 });
    let body: unknown;
    try { body = JSON.parse(text); } catch { body = null; }
    if (!body || typeof body !== "object" || Array.isArray(body)) return NextResponse.json({ detail: "Invalid saved screen request." }, { status: 400 });
    const { action, ...payload } = body as Record<string, unknown>;
    let route: string;
    if (action === "save") route = "/personal-saved-screens";
    else if (action === "remove") route = "/personal-saved-screens/remove";
    else return NextResponse.json({ detail: "Invalid saved screen action." }, { status: 400 });
    const response = await fetch(`${config.apiBaseUrl}${route}`, {
      method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload), cache: "no-store",
    });
    return new NextResponse(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/json" } });
  } catch { return NextResponse.json({ detail: "Saved screen backend is unavailable." }, { status: 502 }); }
}
