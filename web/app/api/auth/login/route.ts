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

// A password typed over the internet must be long: with the per-client limit a short one could
// still be guessed from many addresses. Plain http on loopback (the owner's own computer) keeps
// the shorter minimum the local setup asks for.
export const MIN_INTERNET_PASSWORD_LENGTH = 16;
// Sign-in sends one short field; anything larger is refused before it is read.
const MAX_BODY_BYTES = 4096;

function backToLogin(request: Request, query: string, status = 303): NextResponse {
  return NextResponse.redirect(new URL(`/login?${query}`, getBaseUrl(request)), { status });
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
    const isFormSubmit =
      contentType.includes("application/x-www-form-urlencoded") ||
      contentType.includes("multipart/form-data");

    // The limit is checked before the body is read, so a refused client costs almost nothing.
    const client = clientKey(request.headers.get("x-forwarded-for"));
    const now = Date.now();
    const gate = loginThrottle.check(client, now);
    if (!gate.allowed) {
      const minutes = Math.ceil(gate.retryAfterMs / 60_000);
      const retryAfter = String(Math.ceil(gate.retryAfterMs / 1000));
      if (isFormSubmit) {
        const response = backToLogin(request, `error=throttled&minutes=${minutes}`);
        response.headers.set("Retry-After", retryAfter);
        return response;
      }
      return NextResponse.json(
        { detail: `Too many failed sign-ins. Try again in ${minutes} minutes.` },
        { status: 429, headers: { "Retry-After": retryAfter } },
      );
    }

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
    if (security.secure && expected.length < MIN_INTERNET_PASSWORD_LENGTH) {
      // Fail closed: a short password is never accepted from the internet.
      if (isFormSubmit) return backToLogin(request, "error=weak");
      return NextResponse.json(
        { detail: `The sign-in password must have at least ${MIN_INTERNET_PASSWORD_LENGTH} characters for use over the internet.` },
        { status: 503 },
      );
    }

    const declared = Number(request.headers.get("content-length") ?? "0");
    if (!Number.isFinite(declared) || declared > MAX_BODY_BYTES) {
      return NextResponse.json({ detail: "Sign-in request too large." }, { status: 413 });
    }
    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) {
      return NextResponse.json({ detail: "Sign-in request too large." }, { status: 413 });
    }

    let credential = ""; // pragma: allowlist secret
    if (contentType.includes("application/x-www-form-urlencoded")) {
      const formCred = new URLSearchParams(raw).get("credential") ?? new URLSearchParams(raw).get("password"); // pragma: allowlist secret
      credential = (formCred ?? "").trim(); // pragma: allowlist secret
    } else if (contentType.includes("multipart/form-data")) {
      const formData = await new Response(raw, { headers: { "content-type": contentType } }).formData();
      const formCred = formData.get("credential") || formData.get("password"); // pragma: allowlist secret
      if (typeof formCred === "string") credential = formCred.trim(); // pragma: allowlist secret
    } else {
      let body: Record<string, unknown> = {};
      try {
        body = JSON.parse(raw) as Record<string, unknown>;
      } catch {
        body = {};
      }
      credential = // pragma: allowlist secret
        typeof body.credential === "string"
          ? body.credential.trim()
          : typeof body.password === "string" // pragma: allowlist secret
            ? (body.password as string).trim() // pragma: allowlist secret
            : "";
    }

    if (!credential || !constantTimeCompare(credential, expected)) {
      loginThrottle.fail(client, now);
      if (isFormSubmit) return backToLogin(request, "error=invalid");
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
    const cookieOptions = getSessionCookieOptions(security.secure);

    if (isFormSubmit) {
      const response = NextResponse.redirect(new URL("/", getBaseUrl(request)), { status: 303 });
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
