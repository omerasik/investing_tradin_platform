/**
 * Personal portfolio workspace contract (research tracking; nothing here is an order path).
 *
 * Money and quantities are canonical decimal STRINGS end to end: the validator never converts them to
 * numbers, and the form builder only ever sends strings. A body that breaks the contract is refused whole.
 */
export const PORTFOLIO_SCHEMA = "personal-portfolio-v1";
export const RECORDED_CLOSE = "RECORDED_CLOSE";
const DECIMAL = /^-?\d+(\.\d+)?$/;
const CURRENCY = /^[A-Z]{3}$/;

export type PortfolioHolding = {
  instrument_id: string; symbol: string; quantity: string; average_cost: string; cost_basis: string;
  realized_pnl: string; price: string | null; price_as_of: string | null; price_source: string | null;
  market_value: string | null; unrealized_pnl: string | null; unrealized_pnl_pct: string | null; weight: string | null;
};
export type PortfolioAllocationRow = { asset_id: string; label: string; weight: string; value: string };
/** Every entry type, its name in the form, and which fields it takes. */
export const TRANSACTION_TYPES = [
  { type: "BUY", label: "Buy", fields: "trade" }, { type: "SELL", label: "Sell", fields: "trade" },
  { type: "DEPOSIT", label: "Deposit", fields: "cash" }, { type: "WITHDRAWAL", label: "Withdrawal", fields: "cash" },
  { type: "DIVIDEND", label: "Dividend", fields: "dividend" }, { type: "INTEREST", label: "Interest", fields: "cash" },
  { type: "FEE", label: "Account fee", fields: "cash" }, { type: "SPLIT", label: "Split", fields: "split" },
] as const;
export type TransactionType = (typeof TRANSACTION_TYPES)[number]["type"];
export const fieldsOf = (type: string) => TRANSACTION_TYPES.find((t) => t.type === type)?.fields ?? null;

export type PortfolioTransaction = {
  transaction_id: string; transaction_type: TransactionType; trade_date: string;
  instrument_id: string | null; symbol: string | null; quantity: string | null; price: string | null; fee: string;
  amount: string | null; currency: string; note: string | null; corrects_transaction_id: string | null;
  recorded_by: string; recorded_at: string; status: "ACTIVE" | "VOIDED"; void_reason: string | null;
  cash_after: string | null; split_new: number | null; split_old: number | null;
};
export type PortfolioSnapshot = {
  base_currency: string; cost_basis_convention: string; cash: string; net_contributions: string; total_fees: string;
  holdings: PortfolioHolding[]; holdings_cost_basis: string; realized_pnl: string;
  valuation_status: "COMPLETE_USER_PROVIDED_UNVERIFIED" | "COMPLETE_WITH_RECORDED_CLOSES" | "PARTIAL" | "NO_OPEN_POSITIONS";
  unvalued_instruments: string[]; valued_market_value: string; holdings_market_value: string | null;
  total_value: string | null; unrealized_pnl: string | null; total_pnl: string | null;
  allocation: PortfolioAllocationRow[] | null; allocation_unavailable_reason: string | null;
  concentration: {
    herfindahl: string; effective_holdings: string; top1_weight: string; top1_asset: string;
    top3_weight: string; top5_weight: string; calculation_version: string;
  } | null;
  concentration_unavailable_reason: string | null;
  unavailable_metrics: { metric: string; reason: string }[];
  verified_market_evidence: string;
  dividends_received: string; interest_received: string; account_fees: string; prices_before_split: string[];
};
/** The return on the money paid in. Annual only for a period of a year or more; a missing figure has its reason. */
export type PortfolioReturn = {
  period_return: string | null; annual_return: string | null; unavailable_reason: string | null; annual_unavailable_reason: string | null;
  start: string | null; end: string | null; days: number | null; calculation_version: string;
};
export type PortfolioView = {
  money_weighted_return: PortfolioReturn;
  schema_version: string;
  portfolio: { portfolio_id: string; name: string; base_currency: string; created_at: string };
  snapshot: PortfolioSnapshot; transactions: PortfolioTransaction[];
  manual_valuations: { instrument_id: string; symbol: string | null; price: string; currency: string; as_of: string; source: string }[];
  /** The newest recorded closes, joined when the portfolio is read. A holding whose split differs keeps its typed price. */
  recorded_prices: { provider: string; invented: boolean; last: string; problems: { code: string; symbol: string; day: string | null; ratio: string | null }[] } | null;
  evidence_classification: string;
};
export type PortfolioSummary = { portfolio_id: string; name: string; base_currency: string; created_at: string };

type Checked<T> = { ok: true; value: T } | { ok: false; reason: string };
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const dec = (v: unknown, nullable = false) => (nullable && v === null) || (typeof v === "string" && DECIMAL.test(v));

export function validatePortfolioList(body: unknown): Checked<PortfolioSummary[]> {
  if (!isObj(body) || !Array.isArray(body.portfolios)) return { ok: false, reason: "PORTFOLIO_LIST_INVALID" };
  for (const p of body.portfolios) {
    if (!isObj(p) || typeof p.portfolio_id !== "string" || typeof p.name !== "string" || typeof p.base_currency !== "string" || !CURRENCY.test(p.base_currency))
      return { ok: false, reason: "PORTFOLIO_LIST_ITEM_INVALID" };
  }
  return { ok: true, value: body.portfolios as PortfolioSummary[] };
}

export function validatePortfolioView(body: unknown): Checked<PortfolioView> {
  if (!isObj(body)) return { ok: false, reason: "PORTFOLIO_BODY_NOT_AN_OBJECT" };
  if (body.schema_version !== PORTFOLIO_SCHEMA) return { ok: false, reason: "PORTFOLIO_SCHEMA_VERSION_UNSUPPORTED" };
  const portfolio = body.portfolio, snap = body.snapshot;
  if (!isObj(portfolio) || typeof portfolio.base_currency !== "string" || !CURRENCY.test(portfolio.base_currency)) return { ok: false, reason: "PORTFOLIO_IDENTITY_INVALID" };
  if (!isObj(snap)) return { ok: false, reason: "PORTFOLIO_SNAPSHOT_MISSING" };
  if (snap.base_currency !== portfolio.base_currency) return { ok: false, reason: "PORTFOLIO_CURRENCY_MISMATCH" };
  for (const k of ["cash", "net_contributions", "total_fees", "holdings_cost_basis", "realized_pnl", "valued_market_value", "dividends_received", "interest_received", "account_fees"])
    if (!dec(snap[k])) return { ok: false, reason: `PORTFOLIO_FIELD_INVALID:${k}` };
  for (const k of ["holdings_market_value", "total_value", "unrealized_pnl", "total_pnl"])
    if (!dec(snap[k], true)) return { ok: false, reason: `PORTFOLIO_FIELD_INVALID:${k}` };
  if (!["COMPLETE_USER_PROVIDED_UNVERIFIED", "COMPLETE_WITH_RECORDED_CLOSES", "PARTIAL", "NO_OPEN_POSITIONS"].includes(String(snap.valuation_status))) return { ok: false, reason: "PORTFOLIO_VALUATION_STATUS_INVALID" };
  // A total must never exist without every price: a number here without a complete valuation is a contract break.
  if (snap.valuation_status === "PARTIAL" && (snap.total_value !== null || snap.unrealized_pnl !== null)) return { ok: false, reason: "PORTFOLIO_TOTAL_WITHOUT_COMPLETE_VALUATION" };
  if (!Array.isArray(snap.holdings) || !Array.isArray(body.transactions) || !Array.isArray(snap.unavailable_metrics) || !Array.isArray(snap.prices_before_split)) return { ok: false, reason: "PORTFOLIO_COLLECTION_MISSING" };
  for (const h of snap.holdings as unknown[]) {
    if (!isObj(h) || !dec(h.quantity) || !dec(h.average_cost) || !dec(h.cost_basis) || !dec(h.market_value, true) || !dec(h.unrealized_pnl, true) || !dec(h.price, true)) return { ok: false, reason: "PORTFOLIO_HOLDING_INVALID" };
    if (h.price !== null && h.price_source !== "USER_PROVIDED_UNVERIFIED" && !(h.price_source === RECORDED_CLOSE && isObj(body.recorded_prices) && h.price_as_of === body.recorded_prices.last))
      return { ok: false, reason: "PORTFOLIO_PRICE_SOURCE_UNSUPPORTED" };
  }
  const recorded = body.recorded_prices;
  if (recorded !== null && (!isObj(recorded) || typeof recorded.provider !== "string" || typeof recorded.invented !== "boolean" || typeof recorded.last !== "string"
    || !Array.isArray(recorded.problems) || recorded.problems.some((p) => !isObj(p) || typeof p.code !== "string" || typeof p.symbol !== "string"))) return { ok: false, reason: "PORTFOLIO_RECORDED_PRICES_INVALID" };
  for (const t of body.transactions as unknown[]) {
    if (!isObj(t) || typeof t.transaction_id !== "string" || !dec(t.fee) || !dec(t.amount, true) || !dec(t.quantity, true) || !dec(t.price, true)
      || (t.transaction_type === "SPLIT") !== (Number.isInteger(t.split_new) && Number.isInteger(t.split_old))) return { ok: false, reason: "PORTFOLIO_TRANSACTION_INVALID" };
  }
  const earned = body.money_weighted_return;
  if (!isObj(earned) || !dec(earned.period_return, true) || !dec(earned.annual_return, true)
    || (earned.period_return === null) !== (typeof earned.unavailable_reason === "string")
    || (earned.annual_return !== null && (earned.period_return === null || !Number.isInteger(earned.days) || Number(earned.days) < 365))) return { ok: false, reason: "PORTFOLIO_RETURN_INVALID" };
  if (Array.isArray(snap.allocation)) {
    for (const a of snap.allocation as unknown[]) if (!isObj(a) || !dec(a.weight) || !dec(a.value)) return { ok: false, reason: "PORTFOLIO_ALLOCATION_INVALID" };
  }
  return { ok: true, value: body as unknown as PortfolioView };
}

export type TradeForm = {
  transaction_type: string; trade_date: string; instrument_id: string; quantity: string; price: string; fee: string; amount: string; note: string;
  split_new: string; split_old: string;
};
const POSITIVE = /^\d{1,16}(\.\d{1,8})?$/;

/** Client-side mirror of the server rules; the server remains the authority. Returns payload or a message. */
export function buildTransactionPayload(form: TradeForm, today: string): { payload: Record<string, unknown> } | { error: string } {
  const type = form.transaction_type;
  const fields = fieldsOf(type);
  if (!fields) return { error: "Choose a transaction type." };
  if (!/^\d{4}-\d{2}-\d{2}$/.test(form.trade_date)) return { error: "Enter the date." };
  if (form.trade_date > today) return { error: "Only completed transactions can be recorded; the date is in the future." };
  const payload: Record<string, unknown> = { transaction_type: type, trade_date: form.trade_date };
  if (form.note.trim()) payload.note = form.note.trim();
  const positive = (v: string) => POSITIVE.test(v.trim()) && Number(v) > 0;
  if (fields !== "cash" && !form.instrument_id) return { error: "Choose an instrument." };
  if (fields === "cash" || fields === "dividend") {
    if (!positive(form.amount)) return { error: "Enter a positive amount (up to 8 decimals)." };
    payload.amount = form.amount.trim();
    if (fields === "dividend") payload.instrument_id = form.instrument_id;
    return { payload };
  }
  if (fields === "split") {
    const terms = [form.split_new.trim(), form.split_old.trim()];
    if (!terms.every((t) => /^[1-9]\d{0,5}$/.test(t) && Number(t) <= 100_000)) return { error: "Enter the split ratio as two whole numbers, for example 4 new for 1 old." };
    if (terms[0] === terms[1]) return { error: "This split ratio changes nothing." };
    return { payload: { ...payload, instrument_id: form.instrument_id, split_new: Number(terms[0]), split_old: Number(terms[1]) } };
  }
  if (!positive(form.quantity)) return { error: "Enter a positive quantity." };
  if (!positive(form.price)) return { error: "Enter a positive execution price." };
  if (form.fee.trim() && !POSITIVE.test(form.fee.trim())) return { error: "Fee must be zero or a positive amount." };
  Object.assign(payload, { instrument_id: form.instrument_id, quantity: form.quantity.trim(), price: form.price.trim(), fee: form.fee.trim() || "0" });
  return { payload };
}

/** Why a figure is missing, in words. The exact code stays with the caller for the tooltip. */
export function reasonLabel(reason: string | null | undefined): string {
  if (!reason) return "Not available.";
  if (reason.startsWith("MISSING_USER_VALUATION")) return "Enter a price for every holding to see this.";
  if (reason === "NO_VERIFIED_VALUATION_HISTORY") return "Needs the closing price of every day. Prices you type in are not enough.";
  if (reason === "NO_BENCHMARK_AND_NO_VERIFIED_VALUATION_HISTORY") return "Needs a benchmark and verified prices over time.";
  if (reason === "NO_MONEY_PAID_IN") return "Record a deposit first.";
  if (reason === "NO_TIME_HAS_PASSED") return "Needs at least one day between the first deposit and the latest price.";
  if (reason === "PRICES_OF_DIFFERENT_DAYS") return "Enter prices of the same day for every holding to see this.";
  if (reason === "PRICES_OLDER_THAN_LAST_ENTRY") return "Enter prices from the day of your last transaction or later.";
  if (reason === "NO_UNIQUE_RATE") return "No single rate describes these deposits and withdrawals.";
  if (reason === "NO_VALUE_TO_ALLOCATE") return "Nothing to split up yet.";
  return `${reason.replaceAll("_", " ").toLowerCase()}.`;
}

const REFUSALS: Record<string, string> = {
  insufficient_cash_for_buy: "Not enough cash in the portfolio on that date for this purchase. Record the deposit that paid for it first.",
  insufficient_cash_for_withdrawal: "Not enough cash in the portfolio on that date for this withdrawal.",
  insufficient_cash_for_fee: "Not enough cash in the portfolio on that date for this fee.",
  dividend_of_an_instrument_never_held: "You had not bought this by that date, so it cannot have paid you a dividend. Check the date.",
  split_without_a_holding: "You did not hold this on that date, so there is nothing to split.",
  split_leaves_no_quantity: "This ratio would leave nothing of the holding. Check the two numbers.",
  sell_exceeds_held_quantity: "You did not hold that many on that date.",
  sell_fee_exceeds_gross_proceeds: "The fee is larger than the sale itself.",
  idempotency_key_reused_with_different_content: "This form was already saved once with other values. Reload the page and check the history before saving again.",
};

/**
 * A server refusal in words. A known rule gets a sentence that says what to do; an unknown one keeps its
 * own words, so a refusal is never hidden. ``voiding`` matters because a void replays the whole ledger.
 */
export function refusalText(detail: unknown, voiding = false): string {
  if (typeof detail !== "string") return Array.isArray(detail) ? "Some fields are not valid." : "The request was refused.";
  const known = REFUSALS[detail.split(":")[0]];
  if (known && voiding) return "A later transaction depends on this one, so it cannot be voided on its own. Void the later one first.";
  return known ?? detail.replaceAll("_", " ");
}

function scaled(text: string): bigint | null {
  if (!POSITIVE.test(text)) return null;
  const [whole, fraction = ""] = text.split(".");
  return BigInt(whole + fraction.padEnd(8, "0"));
}

/**
 * What a purchase costs or a sale brings in, exact, for the form's preview. The fee is added to a
 * purchase and taken from a sale, as the ledger does. Null until the inputs make sense.
 */
export function tradeTotal(type: string, quantity: string, price: string, fee: string): string | null {
  const [q, p, f] = [scaled(quantity.trim()), scaled(price.trim()), scaled(fee.trim() || "0")];
  if (q === null || p === null || f === null || q === 0n || p === 0n) return null;
  const gross = q * p;
  const total = type === "SELL" ? gross - f * 10n ** 8n : gross + f * 10n ** 8n;
  if (total < 0n) return null;
  const text = total.toString().padStart(17, "0");
  return `${text.slice(0, -16)}.${text.slice(-16)}`;
}

export function newIdempotencyKey(): string {
  return globalThis.crypto.randomUUID();
}
