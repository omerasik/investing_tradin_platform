import { NextResponse } from "next/server";

import { loadDashboardConfig, resolveDashboardOperatorToken } from "../../dashboard-config";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Server-side boundary: a closed set of actions mapped to exact backend paths; the token never reaches the browser. */
export async function POST(request: Request) {
  const origin = request.headers.get("origin"); const host = request.headers.get("host");
  let originHost: string | null = null;
  try { originHost = origin ? new URL(origin).host : null; } catch { originHost = null; }
  if (!originHost || !host || originHost !== host) return NextResponse.json({ detail: "Cross-origin portfolio write refused." }, { status: 403 });
  try {
    const config = loadDashboardConfig(); const token = resolveDashboardOperatorToken(config);
    if (!config.apiBaseUrl || !token) return NextResponse.json({ detail: "Server-side portfolio configuration is unavailable." }, { status: 503 });
    const body: unknown = await request.json();
    if (!body || typeof body !== "object" || Array.isArray(body)) return NextResponse.json({ detail: "Invalid portfolio request." }, { status: 400 });
    const { action, portfolio_id: portfolioId, transaction_id: transactionId, ...payload } = body as Record<string, unknown>;
    let route: string;
    if (action === "create_portfolio") route = "/personal-portfolios";
    else if (action === "record_rate") route = "/personal-exchange-rates";
    else if (typeof portfolioId === "string" && UUID.test(portfolioId) && action === "record_transaction") route = `/personal-portfolios/${portfolioId}/transactions`;
    else if (typeof portfolioId === "string" && UUID.test(portfolioId) && action === "record_valuation") route = `/personal-portfolios/${portfolioId}/valuations`;
    else if (typeof portfolioId === "string" && UUID.test(portfolioId) && action === "plan_rebalance") route = `/personal-portfolios/${portfolioId}/rebalance-plan`;
    else if (typeof portfolioId === "string" && UUID.test(portfolioId) && action === "stress_test") route = `/personal-portfolios/${portfolioId}/stress-test`;
    else if (typeof portfolioId === "string" && UUID.test(portfolioId) && action === "void_transaction" && typeof transactionId === "string" && UUID.test(transactionId)) route = `/personal-portfolios/${portfolioId}/transactions/${transactionId}/void`;
    else return NextResponse.json({ detail: "Invalid portfolio action." }, { status: 400 });
    const response = await fetch(`${config.apiBaseUrl}${route}`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload), cache: "no-store" });
    return new NextResponse(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/json" } });
  } catch { return NextResponse.json({ detail: "Portfolio backend is unavailable." }, { status: 502 }); }
}
