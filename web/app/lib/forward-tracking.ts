import { isObj } from "./rebalance";
import { count, type Checked } from "./trade-journal";

/** One fixed rule followed forward with virtual money. The server calculated every figure; here they are only shown. */
export const TRACKING_VERSION = "forward-tracking-v1";

export type Position = "LONG" | "SHORT" | "FLAT" | "UNCHANGED";
export type TrackedMarket = {
  symbol: string; next_position: Position; missing_days: string[];
  position?: Position; since?: string | null; closed_trades?: number; net_return?: string; max_drawdown?: string; holding?: string;
};
export type TrackingReport = {
  state: "COLLECTING" | "RUNNING"; made_at: string; through: string | null; settled: string | null; markets: TrackedMarket[];
  together: { net_return: string; with_double_costs: string; max_drawdown: string; holding: string; settled_net_return: string | null } | null;
  curve: { day: string; rule: string; holding: string }[];
};
export const PILOT_VERSION = "prospective-pilot-v1";

export type PilotStatus = "NOT_CONNECTED" | "NOT_STARTED" | "WARMING_UP" | "RUNNING" | "WAITING_FOR_DATA" | "BLOCKED" | "COMPLETE";
export type PilotEvent = {
  day: string; market: string; action: "OPEN" | "CLOSE"; side: "LONG" | "SHORT"; price: string; reason: string;
  evidence?: { decided_on: string; close: string; compared_on: string; compared_close: string };
  result?: string; trading_cost?: string; funding?: string;
};
export type PilotDay = { day: string; change: string; total: string; drawdown: string; open_positions: number; actions: number };
export type PilotReport = {
  made_at: string; problem: string | null; data_through: string | null; settled: string | null;
  account: { net_return: string; max_drawdown: string; drawdown_limit_crossed: boolean; open_positions: number; places: number } | null;
  days: PilotDay[]; events: PilotEvent[];
  markets?: { market: string; missing_days: string[] }[];
};
export type Pilot = {
  status: PilotStatus; report: PilotReport | null; not_started: { account: string; needs: string }[];
  declaration: { hash: string; warm_up_first_day: string; first_decision: string; active_first_day: string; active_last_day: string; drawdown_limit: string };
  observations?: { contemporaneous: string[]; recovered: string[] };
};

/** How the daily job of a hosted terminal is doing; null or absent on the owner's own terminal. */
export type HostedRun = { sequence: number; last_run_at: string | null; problem: string | null; stale: boolean };

export type Tracking = {
  connected: boolean; report: TrackingReport | null; pilot: Pilot; hosted?: HostedRun | null;
  declaration: { hash: string; declared_on: string; first_day: string; first_decision: string; markets: string[]; costs: Record<string, string>; judgement: { after: string } };
};

const isDay = (value: unknown): boolean => typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value);
const isNumber = (value: unknown): boolean => typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value);
const POSITIONS = ["LONG", "SHORT", "FLAT", "UNCHANGED"];

function badMarket(row: unknown, running: boolean): boolean {
  if (!isObj(row) || typeof row.symbol !== "string" || !POSITIONS.includes(String(row.next_position)) || !Array.isArray(row.missing_days) || !row.missing_days.every(isDay)) return true;
  return running && (!POSITIONS.includes(String(row.position)) || !(row.since === null || isDay(row.since)) || !count(row.closed_trades) || ![row.net_return, row.max_drawdown, row.holding].every(isNumber));
}

function badReport(report: unknown): string | null {
  if (!isObj(report) || !["COLLECTING", "RUNNING"].includes(String(report.state)) || typeof report.made_at !== "string") return "TRACKING_REPORT_INVALID";
  if (![report.through, report.settled].every((day) => day === null || isDay(day)) || !Array.isArray(report.markets) || !Array.isArray(report.curve)) return "TRACKING_REPORT_INVALID";
  const running = report.state === "RUNNING";
  if (report.markets.some((row) => badMarket(row, running))) return "TRACKING_MARKET_INVALID";
  if (!running) return report.together === null && report.curve.length === 0 ? null : "TRACKING_RESULT_TOO_EARLY";
  const { together } = report;
  if (!isObj(together) || ![together.net_return, together.with_double_costs, together.max_drawdown, together.holding].every(isNumber) || !(together.settled_net_return === null || isNumber(together.settled_net_return))) return "TRACKING_RESULT_INVALID";
  return report.curve.length >= 2 && report.curve.every((point) => isObj(point) && isDay(point.day) && isNumber(point.rule) && isNumber(point.holding)) ? null : "TRACKING_CURVE_INVALID";
}

const STATUSES = ["NOT_CONNECTED", "NOT_STARTED", "WARMING_UP", "RUNNING", "WAITING_FOR_DATA", "BLOCKED", "COMPLETE"];

function badEvent(event: unknown): boolean {
  if (!isObj(event) || !isDay(event.day) || typeof event.market !== "string" || !["OPEN", "CLOSE"].includes(String(event.action))) return true;
  if (!["LONG", "SHORT"].includes(String(event.side)) || !isNumber(event.price) || typeof event.reason !== "string") return true;
  if (event.action === "CLOSE") return ![event.result, event.trading_cost, event.funding].every(isNumber);
  const { evidence } = event;
  return !isObj(evidence) || ![evidence.decided_on, evidence.compared_on].every(isDay) || ![evidence.close, evidence.compared_close].every(isNumber);
}

function badPilot(pilot: unknown): boolean {
  if (!isObj(pilot) || pilot.version !== PILOT_VERSION || !STATUSES.includes(String(pilot.status)) || !Array.isArray(pilot.not_started)) return true;
  const { declaration, report } = pilot;
  if (!isObj(declaration) || declaration.money !== "VIRTUAL" || declaration.authority !== "RESEARCH_ONLY" || !/^[0-9a-f]{64}$/.test(String(declaration.hash))) return true;
  if (![declaration.warm_up_first_day, declaration.first_decision, declaration.active_first_day, declaration.active_last_day].every(isDay) || !isNumber(declaration.drawdown_limit)) return true;
  const { observations } = pilot;
  if (observations !== undefined && !(isObj(observations) && [observations.contemporaneous, observations.recovered].every((list) => Array.isArray(list) && list.every(isDay)))) return true;
  if (report === null) return false;
  if (!isObj(report) || !(report.problem === null || typeof report.problem === "string") || ![report.data_through, report.settled].every((day) => day === null || isDay(day))) return true;
  const { account, days, events } = report;
  if (!Array.isArray(days) || !Array.isArray(events) || events.some(badEvent)) return true;
  if (report.markets !== undefined && !(Array.isArray(report.markets) && report.markets.every((row) => isObj(row) && typeof row.market === "string" && Array.isArray(row.missing_days) && row.missing_days.every(isDay)))) return true;
  if (days.some((row) => !isObj(row) || !isDay(row.day) || ![row.change, row.total, row.drawdown].every(isNumber) || !count(row.open_positions) || !count(row.actions))) return true;
  return !(account === null || isObj(account) && [account.net_return, account.max_drawdown].every(isNumber) && typeof account.drawdown_limit_crossed === "boolean" && count(account.open_positions) && count(account.places));
}

const badHosted = (hosted: unknown): boolean => hosted !== undefined && hosted !== null && !(isObj(hosted) && count(hosted.sequence) && typeof hosted.stale === "boolean"
  && [hosted.last_run_at, hosted.problem].every((value) => value === null || typeof value === "string"));

export function validateTracking(body: unknown): Checked<Tracking> {
  if (!isObj(body) || body.version !== TRACKING_VERSION || body.authority !== "RESEARCH_ONLY" || typeof body.connected !== "boolean") return { ok: false, reason: "TRACKING_LABEL_INVALID" };
  const { declaration } = body;
  if (!isObj(declaration) || declaration.money !== "VIRTUAL" || ![declaration.declared_on, declaration.first_day, declaration.first_decision].every(isDay)
    || !/^[0-9a-f]{64}$/.test(String(declaration.hash)) || !isObj(declaration.costs) || !isObj(declaration.judgement) || !isDay(declaration.judgement.after)) return { ok: false, reason: "TRACKING_DECLARATION_INVALID" };
  if (badPilot(body.pilot)) return { ok: false, reason: "PILOT_INVALID" };
  if (badHosted(body.hosted)) return { ok: false, reason: "HOSTED_RUN_INVALID" };
  const problem = body.report === null ? null : badReport(body.report);
  return problem ? { ok: false, reason: problem } : { ok: true, value: body as Tracking };
}

export const POSITION_WORDS: Record<Position, string> = { LONG: "Long", SHORT: "Short", FLAT: "None", UNCHANGED: "As before" };
export const marketName = (symbol: string): string => symbol.replace(/USDT$/, "");
