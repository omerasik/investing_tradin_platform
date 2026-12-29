/** Research results and bounded backtests as the server sends them. A missing value is ``null`` and is shown in words. */

export const CLASS_LABELS: Record<string, string> = {
  EXPLORATORY: "Exploratory research", REJECTED: "Rejected", UNCALIBRATED: "Not calibrated", SYNTHETIC: "Invented test data",
  HISTORICAL_REAL: "Recorded real prices", FORWARD_TRACKED: "Tracked forward", INDEPENDENTLY_VALIDATED: "Independently validated",
  MISSING_EVIDENCE: "Evidence missing",
};

export const VERDICT_LABELS: Record<string, string> = {
  REJECTED: "Rejected", CANDIDATE: "Worth a look, not validated", NOT_VALIDATED: "Not validated", NOT_SHOWN: "No edge shown",
  SHOWN_FORWARD: "Held up forward", RUNNING: "Still being tracked", WAITING: "Waiting for prices", LIMIT_BROKEN: "Ended at its loss limit",
  COLLECTING: "Collecting prices", REPLAY_ONLY: "Historical replay", WORTH_NEW_EVIDENCE: "Worth a look, not validated",
  SCREENED_ONLY: "Quick screen only",
};

export const MISSING_LABELS: Record<string, string> = {
  strategies: "Strategies", curve: "Equity curve", monthly: "Monthly returns", benchmarks: "Comparisons", individual_trades: "Single trades",
  sharpe: "Sharpe ratio", win_rate: "Win rate", trading_cost: "Trading costs", funding: "Funding", liquidations: "Liquidations", max_drawdown: "Deepest fall",
};

export type Metrics = Record<
  "net_return" | "yearly_return" | "max_drawdown" | "sharpe" | "sortino" | "calmar" | "win_rate" | "trades" | "trading_cost" | "funding"
  | "liquidations" | "lowest_margin_ratio" | "with_higher_costs" | "p_value", number | null>;

export type StrategyRow = {
  key: string; name: string; asset: string | null; timeframe: string | null; from: string | null; to: string | null; verdict: string | null;
  metrics: Metrics; yearly_is_calculated: boolean;
};

export type Benchmark = { name: string; market: string | null; net_return: number | null; max_drawdown: number | null; sharpe?: number | null };
export type Trade = { direction: string; opened_at: string; closed_at: string; entry_price: string; exit_price: string; net: string; trading_cost: string; funding: string; exit_reason: string };
export type Strategy = StrategyRow & {
  explanation: string | null; parameters: unknown; reasons: string[]; benchmarks: Benchmark[]; curve: (string | number | null)[][];
  monthly: [string, number | string | null][]; trades: Trade[] | null; markets: (Metrics & { asset: string | null; position?: string | null })[];
};

export type ResultSummary = {
  id: string; kind: string; title: string; provenance: string; data: string; classes: string[]; experiment: string | null; made_at: string | null;
  period: [string | null, string | null]; strategies: StrategyRow[];
};
export type ResultList = { authority: string; results: ResultSummary[]; problems: { name: string; reason: string }[]; unavailable: { name: string; note: string }[] };
export type ResultView = Omit<ResultSummary, "strategies"> & {
  authority: string; content_hash: string | null; missing: string[]; limitations: string[]; costs: Record<string, string> | null;
  details: Record<string, unknown>; strategies: Strategy[];
};

export type BacktestOffer = {
  authority: string; connected: boolean; ready: boolean; synthetic: boolean;
  markets: { symbol: string; first: string; last: string; months: number }[];
  templates: { key: string; label: string; explanation: string; lengths: string[] }[]; directions: string[];
  presets: { key: string; explanation: string; timeframe: string }[]; limitations: string[];
};

export type Checked<T> = { ok: true; value: T } | { ok: false; reason: string };

function research<T>(value: unknown, field: string, what: string): Checked<T> {
  const body = value as Record<string, unknown> | null;
  return body && typeof body === "object" && body.authority === "RESEARCH_ONLY" && Array.isArray(body[field])
    ? { ok: true, value: body as T } : { ok: false, reason: `${what}_INVALID` };
}
export const validateResultList = (value: unknown) => research<ResultList>(value, "results", "RESULT_LIST");
export const validateResult = (value: unknown) => research<ResultView>(value, "strategies", "RESULT");
export const validateOffer = (value: unknown) => research<BacktestOffer>(value, "templates", "BACKTEST_OFFER");

export const percent = (value: number | null | undefined, digits = 1): string | null =>
  value === null || value === undefined ? null : `${value > 0 ? "+" : ""}${(value * 100).toFixed(digits)}%`;
export const share = (value: number | null | undefined): string | null =>
  value === null || value === undefined ? null : `${(value * 100).toFixed(1)}%`;
export const figure = (value: number | null | undefined, digits = 2): string | null =>
  value === null || value === undefined ? null : value.toFixed(digits);
export const resultHref = (id: string, strategy?: string): string =>
  `/strategy-lab/results/${encodeURIComponent(id)}${strategy ? `?s=${encodeURIComponent(strategy)}` : ""}`;

export type ComparisonRow = StrategyRow & { result: ResultSummary };
export type SortKey = "name" | "net_return" | "yearly_return" | "max_drawdown" | "sharpe" | "win_rate" | "trades";

/** Every strategy of every result, filtered by words and class and sorted. Rows without the value come last, never as zero. */
export function compareRows(results: ResultSummary[], words: string, cls: string, key: SortKey, ascending: boolean): ComparisonRow[] {
  const wanted = words.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const rows = results.filter((result) => !cls || result.classes.includes(cls))
    .flatMap((result) => result.strategies.map((row) => ({ ...row, result })))
    .filter((row) => {
      const text = [row.name, row.asset, row.result.title, row.verdict, row.from, row.to].join(" ").toLowerCase();
      return wanted.every((word) => text.includes(word));
    });
  const value = (row: ComparisonRow) => (key === "name" ? row.name : row.metrics[key]);
  return rows.sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    const order = typeof x === "string" ? x.localeCompare(String(y)) : x - (y as number);
    return ascending ? order : -order;
  });
}

export type BacktestForm = {
  markets: string[]; timeframe: string; start: string; end: string; capital: string; fee: string; spread: string; slippage: string;
  strategy: string; direction: string; length: string; entry: string; exit: string; sizing: "fraction" | "risk"; fraction: string; risk: string;
  maxFraction: string; stop: string; target: string; trailing: string; holding: string; cooldown: string; rate: string; source: string;
};

export const EMPTY_FORM: BacktestForm = {
  markets: [], timeframe: "1d", start: "", end: "", capital: "", fee: "", spread: "", slippage: "", strategy: "", direction: "both", length: "",
  entry: "", exit: "", sizing: "fraction", fraction: "", risk: "", maxFraction: "", stop: "", target: "", trailing: "", holding: "", cooldown: "", rate: "", source: "",
};

/** A percent typed by a person as the fraction the engine reads, without binary rounding. */
export function fractionOf(percentText: string): string {
  const text = percentText.trim();
  if (!/^\d{1,3}(\.\d{1,8})?$/.test(text)) return text;
  const [whole, part = ""] = text.split(".");
  const digits = `${whole.padStart(3, "0")}${part}`;
  return `${digits.slice(0, -part.length - 2)}.${digits.slice(-part.length - 2)}`.replace(/^0+(?=\d)/, "").replace(/\.?0+$/, "") || "0";
}

/** The request of the server. ``preset`` rules carry their own size and exits; nothing is filled in for the person. */
export function backtestRequest(form: BacktestForm): Record<string, unknown> {
  const [kind, name] = form.strategy.split(":");
  const sizing = form.sizing === "fraction" ? { kind: "fraction", fraction: fractionOf(form.fraction) }
    : { kind: "risk", risk_percent: form.risk.trim(), max_fraction: fractionOf(form.maxFraction) };
  const strategy = kind === "preset" ? { preset: name } : {
    template: name, direction: form.direction, sizing, ...(name === "breakout" ? { entry: form.entry.trim(), exit: form.exit.trim() } : { length: form.length.trim() }),
    stop_percent: form.stop.trim(), target_percent: form.target.trim(), trailing_percent: form.trailing.trim(), max_holding: form.holding.trim(), cooldown: form.cooldown.trim(),
  };
  return {
    markets: form.markets, timeframe: form.timeframe, start: form.start, end: form.end, capital: form.capital.trim(),
    costs: { fee_percent: form.fee.trim(), half_spread_percent: form.spread.trim(), slippage_percent: form.slippage.trim(), long_carry_percent_per_year: "0", short_carry_percent_per_year: "0" },
    strategy, ...(form.rate.trim() || form.source.trim() ? { maintenance: { rate: fractionOf(form.rate), source: form.source.trim() } } : {}),
  };
}

/** The costs that the fixed-rule trials declared, offered for their own rules only and never filled in unasked. */
export const trialCosts = (preset: string): Pick<BacktestForm, "fee" | "spread" | "slippage"> =>
  ({ fee: preset.startsWith("risk-") ? "0.05" : "0.02", spread: "0", slippage: "0.02" });

export async function postJson(url: string, body: BodyInit, type: string): Promise<{ ok: true; value: Record<string, unknown> } | { ok: false; code: string; message: string }> {
  try {
    const response = await fetch(url, { method: "POST", headers: { "Content-Type": type }, body });
    const data = await response.json().catch(() => null) as { detail?: { code?: string; message?: string } | string } & Record<string, unknown> | null;
    if (response.ok && data) return { ok: true, value: data };
    const detail = data?.detail;
    return { ok: false, code: typeof detail === "object" ? detail?.code ?? "" : "", message: typeof detail === "object" ? detail?.message ?? "" : detail ?? "" };
  } catch { return { ok: false, code: "", message: "The server could not be reached." }; }
}

export const IMPORT_PROBLEMS: Record<string, string> = {
  report_hash_is_wrong: "The file was changed after it was written. It was not stored.",
  not_a_report: "The file is not a report.",
  unknown_kind: "This kind of report is not supported.",
  report_unreadable: "The report cannot be read.",
  file_is_empty: "The file is empty.",
  file_too_large: "The file is too large.",
  archive_too_large: "The archive is too large.",
  archive_damaged: "The archive is damaged.",
  file_type_not_supported: "Choose a .json or .jsonl report, or a .zip of reports.",
  no_supported_report: "No supported report was found in the file.",
  not_a_bundle: "The archive is not an evidence bundle.",
  bundle_damaged: "The evidence bundle is damaged.",
  bundle_incomplete: "The evidence bundle is incomplete.",
  bundle_invalid: "The evidence bundle is invalid.",
};
