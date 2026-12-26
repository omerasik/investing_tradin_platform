import { NextRequest, NextResponse } from "next/server";
import { LOCALES, type Locale } from "../../../i18n/translate";
import { resolveCookieSecurity } from "../../lib/cookie-security";
import { LOCALE_COOKIE } from "../../lib/preferences";

export const dynamic = "force-dynamic";

/** Only a path of this site: no other host, no scheme, no backslash. */
const safePath = (value: FormDataEntryValue | null): string =>
  typeof value === "string" && /^\/(?![/\\])[^\\\s]*$/.test(value) ? value : "/dashboard";

/**
 * The language button before the page's script has started: stores the choice and goes back to the same page.
 * The cookie is a display preference like the theme; it grants nothing.
 */
export async function POST(request: NextRequest) {
  const form = await request.formData();
  const chosen = form.get("to");
  if (typeof chosen !== "string" || !LOCALES.includes(chosen as Locale)) return NextResponse.json({ ok: false }, { status: 400 });
  const security = resolveCookieSecurity(request.url, request.headers.get("x-forwarded-proto"), request.headers.get("x-forwarded-host"), request.headers.get("host"));
  const response = new NextResponse(null, { status: 303, headers: { Location: safePath(form.get("back")) } });
  response.cookies.set(LOCALE_COOKIE, chosen, { path: "/", maxAge: 31_536_000, sameSite: "lax", secure: security.ok && security.secure });
  return response;
}
