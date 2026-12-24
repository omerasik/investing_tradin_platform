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
export type Tracking = {
  connected: boolean; report: TrackingReport | null;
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

export function validateTracking(body: unknown): Checked<Tracking> {
  if (!isObj(body) || body.version !== TRACKING_VERSION || body.authority !== "RESEARCH_ONLY" || typeof body.connected !== "boolean") return { ok: false, reason: "TRACKING_LABEL_INVALID" };
  const { declaration } = body;
  if (!isObj(declaration) || declaration.money !== "VIRTUAL" || ![declaration.declared_on, declaration.first_day, declaration.first_decision].every(isDay)
    || !/^[0-9a-f]{64}$/.test(String(declaration.hash)) || !isObj(declaration.costs) || !isObj(declaration.judgement) || !isDay(declaration.judgement.after)) return { ok: false, reason: "TRACKING_DECLARATION_INVALID" };
  const problem = body.report === null ? null : badReport(body.report);
  return problem ? { ok: false, reason: problem } : { ok: true, value: body as Tracking };
}

export const POSITION_WORDS: Record<Position, string> = { LONG: "Long", SHORT: "Short", FLAT: "None", UNCHANGED: "As before" };
export const marketName = (symbol: string): string => symbol.replace(/USDT$/, "");
