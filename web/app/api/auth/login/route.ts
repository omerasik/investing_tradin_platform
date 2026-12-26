import { NextResponse } from "next/server";
import {
  constantTimeCompare,
  createSessionToken,
  getSessionCookieOptions,
  getSessionSecret,
  SESSION_COOKIE_NAME,
} from "../../../session";
import { resolveCookieSecurity } from "../../../lib/cookie-security";
import { clientKey, loginThrottle } from "../../../lib/login-throttle";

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

export async function POST(request: Request) {
  try {
    const expected = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN?.trim();
    if (!expected) {
      return NextResponse.json(
        { detail: "Dashboard authentication is not configured." },
        { status: 503 },
      );
    }

    const contentType = request.headers.get("content-type") || "";
    let credential = ""; // pragma: allowlist secret
    const isFormSubmit =
      contentType.includes("application/x-www-form-urlencoded") ||
      contentType.includes("multipart/form-data");

    if (isFormSubmit) {
      const formData = await request.formData();
      const formCred = formData.get("credential") || formData.get("password"); // pragma: allowlist secret
      if (typeof formCred === "string") {
        credential = formCred.trim(); // pragma: allowlist secret
      }
    } else {
      const body = (await request.json().catch(() => ({}))) as Record<string, unknown>;
      credential = // pragma: allowlist secret
        typeof body.credential === "string"
          ? body.credential.trim()
          : typeof body.password === "string" // pragma: allowlist secret
            ? (body.password as string).trim() // pragma: allowlist secret
            : "";
    }

    const client = clientKey(request.headers.get("x-forwarded-for"));
    const now = Date.now();
    const gate = loginThrottle.check(client, now);
    if (!gate.allowed) {
      const minutes = Math.ceil(gate.retryAfterMs / 60_000);
      const message = `Too many failed sign-ins. Try again in ${minutes} minutes.`;
      const retryAfter = String(Math.ceil(gate.retryAfterMs / 1000));
      if (isFormSubmit) {
        const loginUrl = new URL(`/login?error=${encodeURIComponent(message)}`, getBaseUrl(request));
        const response = NextResponse.redirect(loginUrl, { status: 303 });
        response.headers.set("Retry-After", retryAfter);
        return response;
      }
      return NextResponse.json({ detail: message }, { status: 429, headers: { "Retry-After": retryAfter } });
    }

    if (!credential || !constantTimeCompare(credential, expected)) {
      loginThrottle.fail(client, now);
      if (isFormSubmit) {
        const baseUrl = getBaseUrl(request);
        const loginUrl = new URL("/login?error=Invalid+dashboard+credentials.", baseUrl);
        return NextResponse.redirect(loginUrl, { status: 303 });
      }
      return NextResponse.json(
        { detail: "Invalid dashboard credentials." },
        { status: 401 },
      );
    }

    const secret = getSessionSecret();
    if (!secret) {
      return NextResponse.json(
        { detail: "Dashboard session secret is not configured." },
        { status: 503 },
      );
    }

    loginThrottle.succeed(client);
    const token = await createSessionToken(secret);
    const security = resolveCookieSecurity(
      request.url,
      request.headers.get("x-forwarded-proto"),
      request.headers.get("x-forwarded-host"),
      request.headers.get("host"),
    );
    if (!security.ok) {
      // Never issue a session cookie without Secure unless the request is plain http on loopback.
      return NextResponse.json(
        { detail: "Dashboard sign-in requires an https origin." },
        { status: 400 },
      );
    }
    const cookieOptions = getSessionCookieOptions(security.secure);

    if (isFormSubmit) {
      const baseUrl = getBaseUrl(request);
      const redirectUrl = new URL("/", baseUrl);
      const response = NextResponse.redirect(redirectUrl, { status: 303 });
      response.cookies.set(SESSION_COOKIE_NAME, token, cookieOptions);
      return response;
    }

    const response = NextResponse.json({ ok: true, message: "Authenticated." }, { status: 200 });
    response.cookies.set(SESSION_COOKIE_NAME, token, cookieOptions);

    return response;
  } catch {
    return NextResponse.json(
      { detail: "Authentication request failed." },
      { status: 500 },
    );
  }
}
