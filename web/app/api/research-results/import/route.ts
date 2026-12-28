import { NextResponse } from "next/server";

import { loadDashboardConfig, resolveDashboardOperatorToken } from "../../../dashboard-config";

/** Above the limit of the server, so that the server's own answer is the one a person reads. */
const MAX_BYTES = 66_000_000;

/** A report or an archive of reports, handed to the server as the bytes it is. The token never reaches the browser. */
export async function POST(request: Request) {
  const origin = request.headers.get("origin"); const host = request.headers.get("host");
  let originHost: string | null = null;
  try { originHost = origin ? new URL(origin).host : null; } catch { originHost = null; }
  if (!originHost || !host || originHost !== host) return NextResponse.json({ detail: "Cross-origin request refused." }, { status: 403 });
  try {
    const config = loadDashboardConfig(); const token = resolveDashboardOperatorToken(config);
    if (!config.apiBaseUrl || !token) return NextResponse.json({ detail: "Server-side calculation configuration is unavailable." }, { status: 503 });
    if (Number(request.headers.get("content-length") ?? 0) > MAX_BYTES) return NextResponse.json({ detail: { code: "file_too_large" } }, { status: 413 });
    const data = await request.arrayBuffer();
    if (data.byteLength > MAX_BYTES) return NextResponse.json({ detail: { code: "file_too_large" } }, { status: 413 });
    const name = new URL(request.url).searchParams.get("name") ?? "";
    const response = await fetch(`${config.apiBaseUrl}/research-results/import?${new URLSearchParams({ name })}`, {
      method: "POST", headers: { "Content-Type": "application/octet-stream", Authorization: `Bearer ${token}` }, body: data, cache: "no-store",
    });
    return new NextResponse(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/json" } });
  } catch { return NextResponse.json({ detail: "The calculation backend is unavailable." }, { status: 502 }); }
}
