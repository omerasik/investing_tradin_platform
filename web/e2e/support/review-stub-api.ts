import { readFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { join } from "node:path";

/**
 * A deterministic stand-in for the protected operator API, used only by the evidence-review browser
 * spec. The dashboard's Next.js server reads the backend server-side, so a browser-level request
 * mock cannot reach it; this stub is what that server is configured (via
 * ``review-stub.dashboard.config.json``) to call. Fixtures are real server output (generated from
 * the Python builders), so the browser exercises the same contract the parsers enforce.
 *
 * ``mode`` selects what every evidence endpoint answers:
 *   populated   -> a populated page (or an OPEN OR-9 gate)
 *   empty       -> the server's own UNAVAILABLE page with a stable reason code
 *   unavailable -> HTTP 503 (backend down)
 *   invalid     -> HTTP 200 whose body breaks the contract (adds a forbidden ``score`` key)
 */
export type StubMode = "populated" | "empty" | "unavailable" | "invalid";

export const STUB_API_PORT = 8791;
export const STUB_OPERATOR_TOKEN = "review-stub-operator-token"; // pragma: allowlist secret

const FIXTURES = join(__dirname, "fixtures");
const PAGES: Record<string, string> = {
  "/operator-dashboard/opportunity-review": "opportunity-review",
  "/operator-dashboard/pit-evidence-coverage": "pit-coverage",
  "/operator-dashboard/research-campaign-summary": "campaign-summary",
};

function fixture(name: string, mode: "populated" | "empty"): Record<string, unknown> {
  return JSON.parse(readFileSync(join(FIXTURES, `${name}.${mode}.json`), "utf8"));
}

function overview(mode: StubMode): Record<string, unknown> {
  const gate = { gate: "OR-9", topic: "which candidates to watch, alerts", evidence: "no ACTIVE watch list recorded" };
  const gates = mode === "empty"
    ? [{ gate: "OR-7", topic: "holdout", status: "OPEN", evidence: "holdout unopened" }]
    : [{ ...gate, status: "OPEN" }];
  return mode === "invalid" ? { owner_gates: [{ ...gate, status: "READY" }] } : { owner_gates: gates };
}

export type StubApi = { setMode(mode: StubMode): void; requests: string[]; close(): Promise<void> };

export async function startStubApi(): Promise<StubApi> {
  let mode: StubMode = "populated";
  const requests: string[] = [];
  const server: Server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://stub.local");
    const send = (status: number, body: unknown) => {
      response.writeHead(status, { "Content-Type": "application/json" });
      response.end(JSON.stringify(body));
    };
    if (request.headers.authorization !== `Bearer ${STUB_OPERATOR_TOKEN}`) return send(401, { detail: "Unauthorized." });
    if (request.method !== "GET") return send(405, { detail: "Method not allowed." });
    requests.push(`${url.pathname}${url.search}`);
    const name = PAGES[url.pathname];
    if (url.pathname === "/operator-dashboard/research-terminal/overview") {
      return mode === "unavailable" ? send(503, { detail: "Dashboard evidence unavailable." }) : send(200, overview(mode));
    }
    if (!name) return send(404, { detail: "Dashboard evidence not found." });
    if (mode === "unavailable") return send(503, { detail: "Dashboard evidence unavailable." });
    if (mode === "invalid") return send(200, { ...fixture(name, "populated"), score: 1 });
    return send(200, fixture(name, mode));
  });
  await new Promise<void>((resolve) => server.listen(STUB_API_PORT, "127.0.0.1", resolve));
  return {
    setMode(next) { mode = next; },
    requests,
    close: () => new Promise<void>((resolve) => { server.close(() => resolve()); }),
  };
}
