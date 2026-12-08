import { NextRequest, NextResponse } from "next/server";
import {
  getClearSessionCookieOptions,
  SESSION_COOKIE_NAME,
} from "../../../session";
import { resolveCookieSecurity } from "../../../lib/cookie-security";

export const dynamic = "force-dynamic";

function getBaseUrl(request: Request): string {
  const host = request.headers.get("x-forwarded-host") || request.headers.get("host");
  const proto =
    request.headers.get("x-forwarded-proto") ||
    (request.url.startsWith("https") ? "https" : "http");
  if (host) {
    return `${proto}://${host}`;
  }
  return request.url;
}

// Clearing a cookie that could only have been set as Secure is harmless, so an undeterminable
// origin clears with Secure rather than guessing non-Secure.
function clearSecure(request: Request): boolean {
  const security = resolveCookieSecurity(
    request.url,
    request.headers.get("x-forwarded-proto"),
    request.headers.get("x-forwarded-host"),
    request.headers.get("host"),
  );
  return security.ok ? security.secure : true;
}

export async function POST(request: NextRequest) {
  const clearOptions = getClearSessionCookieOptions(clearSecure(request));

  // If request came from a form submit that expects a redirect:
  const acceptHeader = request.headers.get("accept") ?? "";
  const wantsHtml = acceptHeader.includes("text/html");

  const baseUrl = getBaseUrl(request);
  const response = wantsHtml
    ? NextResponse.redirect(new URL("/login", baseUrl), { status: 303 })
    : NextResponse.json({ ok: true, message: "Logged out." }, { status: 200 });

  response.cookies.set(SESSION_COOKIE_NAME, "", clearOptions);
  // Also clean up any legacy cookie if present
  response.cookies.set("dashboard_view_token", "", clearOptions);

  return response;
}

export async function GET(request: NextRequest) {
  // Support standard GET redirect to login while clearing session
  const clearOptions = getClearSessionCookieOptions(clearSecure(request));

  const baseUrl = getBaseUrl(request);
  const response = NextResponse.redirect(new URL("/login", baseUrl), { status: 303 });
  response.cookies.set(SESSION_COOKIE_NAME, "", clearOptions);
  response.cookies.set("dashboard_view_token", "", clearOptions);

  return response;
}
