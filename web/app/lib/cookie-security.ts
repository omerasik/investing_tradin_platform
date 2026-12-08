// Decides whether the session cookie must carry the Secure attribute.
//
// Fail closed: Secure is set whenever the request is demonstrably https (request URL or the
// first X-Forwarded-Proto token, which tailscale serve sets for TLS-terminated requests). A
// non-Secure cookie is issued ONLY for plain http on a loopback host (local development and
// the CI e2e run). Anything else - plain http on a non-loopback host, a spoofed or unknown
// forwarded scheme, an undeterminable host - is refused rather than silently downgraded.

export type CookieSecurity = { ok: true; secure: boolean } | { ok: false };

const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

function hostnameOf(host: string | null): string {
  const value = (host ?? "").trim().toLowerCase();
  if (value.startsWith("[")) {
    const end = value.indexOf("]");
    return end === -1 ? value : value.slice(0, end + 1);
  }
  const colon = value.lastIndexOf(":");
  return colon === -1 || value.indexOf(":") !== colon ? value : value.slice(0, colon);
}

export function resolveCookieSecurity(
  requestUrl: string,
  forwardedProto: string | null,
  forwardedHost: string | null,
  host: string | null,
): CookieSecurity {
  const proto = (forwardedProto ?? "").split(",")[0].trim().toLowerCase();
  if (proto === "https") {
    return { ok: true, secure: true };
  }
  if (proto === "" && requestUrl.toLowerCase().startsWith("https://")) {
    return { ok: true, secure: true };
  }
  const plainHttp = proto === "http" || (proto === "" && requestUrl.toLowerCase().startsWith("http://"));
  const authority = hostnameOf(forwardedHost || host);
  if (plainHttp && LOOPBACK_HOSTS.has(authority)) {
    return { ok: true, secure: false };
  }
  return { ok: false };
}
