"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Metric, Panel, StateNotice } from "../ui/panel";
import { formatPercent, formatPrice, formatRatio, signOf } from "../../lib/format-decimal";
import {
  TRANSACTION_TYPES, buildTransactionPayload, fieldsOf, newIdempotencyKey, reasonLabel, valuationStatusText,
  type PortfolioHolding, type PortfolioSummary, type PortfolioTransaction, type PortfolioView, type TradeForm,
} from "../../lib/personal-portfolio";

type Instrument = { instrument_id: string; symbol: string; instrument_type: string; currency: string };

const SWATCH_FILL = ["fill-accent", "fill-positive", "fill-warning", "fill-blocked", "fill-negative", "fill-fg-subtle"];
const SWATCH = ["bg-accent", "bg-positive", "bg-warning", "bg-blocked", "bg-negative", "bg-fg-subtle"];
const money = (v: string | null | undefined, ccy: string) => {
  const t = formatRatio(v);
  return t === null ? <span className="text-fg-subtle" title="Unavailable">Unavailable</span> : <>{t} <span className="text-fg-subtle">{ccy}</span></>;
};
const pnlClass = (v: string | null | undefined) => (signOf(v) === "negative" ? "text-negative-fg" : signOf(v) === "positive" ? "text-positive-fg" : "");

async function post(body: Record<string, unknown>): Promise<{ ok: true; json: Record<string, unknown> } | { ok: false; message: string }> {
  try {
    const response = await fetch("/api/personal-portfolios", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const json = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    if (response.ok) return { ok: true, json };
    const detail = typeof json.detail === "string" ? json.detail : Array.isArray(json.detail) ? "Some fields are invalid." : "Request refused.";
    return { ok: false, message: detail.replaceAll("_", " ") };
  } catch { return { ok: false, message: "The portfolio service did not answer." }; }
}

const field = "ui h-8 w-full rounded-md border border-line bg-surface-inset px-2 text-sm text-fg";
const button = "ui min-h-8 py-1 rounded-md border border-line bg-accent-solid px-3 text-sm font-medium text-white disabled:opacity-50";
const ghost = "ui min-h-8 py-1 rounded-md border border-line bg-surface px-3 text-sm text-fg";

function Label({ text, children }: { text: string; children: React.ReactNode }) {
  return <label className="block text-2xs font-medium text-fg-subtle">{text}<div className="mt-1 normal-case tracking-normal">{children}</div></label>;
}

function CreatePortfolio({ onDone }: { onDone: (id: string) => void }) {
  const [name, setName] = useState(""); const [ccy, setCcy] = useState(""); const [err, setErr] = useState<string | null>(null);
  const [key] = useState(newIdempotencyKey);
  const [busy, setBusy] = useState(false);
  return (
    <form className="grid gap-3 sm:grid-cols-[1fr_8rem_auto] sm:items-end" data-testid="create-portfolio-form" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      if (!name.trim()) return setErr("Enter a portfolio name.");
      if (!/^[A-Z]{3}$/.test(ccy)) return setErr("Choose the base currency explicitly (3-letter code, e.g. USD).");
      setBusy(true);
      const r = await post({ action: "create_portfolio", name: name.trim(), base_currency: ccy, idempotency_key: key });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      onDone(String(r.json.portfolio_id));
    }}>
      <Label text="Portfolio name"><input className={field} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} data-testid="portfolio-name" /></Label>
      <Label text="Base currency"><input className={field} value={ccy} maxLength={3} placeholder="USD" onChange={(e) => setCcy(e.target.value.toUpperCase())} data-testid="portfolio-currency" /></Label>
      <button className={button} disabled={busy} type="submit" data-testid="create-portfolio">Create portfolio</button>
      {err ? <p role="alert" className="m-0 text-xs text-negative-fg sm:col-span-3" data-testid="create-error">{err}</p> : null}
    </form>
  );
}

function TransactionForm({ view, instruments, today, onDone }: { view: PortfolioView; instruments: Instrument[]; today: string; onDone: () => void }) {
  const empty: TradeForm = { transaction_type: "BUY", trade_date: today, instrument_id: "", quantity: "", price: "", fee: "", amount: "", note: "", split_new: "", split_old: "" };
  const [form, setForm] = useState<TradeForm>(empty); const [err, setErr] = useState<string | null>(null);
  const [key, setKey] = useState(newIdempotencyKey); const [busy, setBusy] = useState(false); const [ok, setOk] = useState<string | null>(null);
  const ccy = view.portfolio.base_currency;
  const eligible = instruments.filter((i) => i.currency === ccy);
  const fields = fieldsOf(form.transaction_type);
  const set = (k: keyof TradeForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  return (
    <form className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="transaction-form" onSubmit={async (e) => {
      e.preventDefault(); setErr(null); setOk(null);
      const built = buildTransactionPayload(form, today);
      if ("error" in built) return setErr(built.error);
      setBusy(true);
      const r = await post({ action: "record_transaction", portfolio_id: view.portfolio.portfolio_id, ...built.payload, idempotency_key: key });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      setOk(r.json.replayed ? "Already recorded (duplicate submission ignored)." : "Recorded.");
      setForm({ ...empty, transaction_type: form.transaction_type, trade_date: form.trade_date }); setKey(newIdempotencyKey()); onDone();
    }}>
      <Label text="Type">
        <select className={field} value={form.transaction_type} onChange={set("transaction_type")} data-testid="tx-type">
          {TRANSACTION_TYPES.map((t) => <option key={t.type} value={t.type}>{t.label}</option>)}
        </select>
      </Label>
      <Label text={fields === "trade" ? "Trade date" : fields === "split" ? "Effective date" : "Booking date"}><input className={field} type="date" max={today} value={form.trade_date} onChange={set("trade_date")} data-testid="tx-date" /></Label>
      {fields !== "cash" ? (
        <Label text="Instrument">
          <select className={field} value={form.instrument_id} onChange={set("instrument_id")} data-testid="tx-instrument">
            <option value="">Select…</option>
            {eligible.map((i) => <option key={i.instrument_id} value={i.instrument_id}>{i.symbol} · {i.instrument_type}</option>)}
          </select>
        </Label>
      ) : null}
      {fields === "cash" || fields === "dividend" ? (
        <Label text={fields === "dividend" ? `Amount credited (${ccy})` : `Amount (${ccy})`}><input className={field} inputMode="decimal" value={form.amount} onChange={set("amount")} data-testid="tx-amount" /></Label>
      ) : fields === "split" ? (
        <>
          <Label text="New shares"><input className={field} inputMode="numeric" value={form.split_new} onChange={set("split_new")} data-testid="tx-split-new" /></Label>
          <Label text="For old shares"><input className={field} inputMode="numeric" value={form.split_old} onChange={set("split_old")} data-testid="tx-split-old" /></Label>
        </>
      ) : (
        <>
          <Label text="Quantity"><input className={field} inputMode="decimal" value={form.quantity} onChange={set("quantity")} data-testid="tx-quantity" /></Label>
          <Label text={`Execution price (${ccy})`}><input className={field} inputMode="decimal" value={form.price} onChange={set("price")} data-testid="tx-price" /></Label>
          <Label text={`Fee (${ccy})`}><input className={field} inputMode="decimal" value={form.fee} placeholder="0" onChange={set("fee")} data-testid="tx-fee" /></Label>
        </>
      )}
      <Label text="Note"><input className={field} value={form.note} maxLength={500} onChange={set("note")} data-testid="tx-note" /></Label>
      <div className="col-span-2 flex items-end gap-3 lg:col-span-4">
        <button className={button} disabled={busy} type="submit" data-testid="tx-submit">Record completed transaction</button>
        <p className="m-0 text-xs text-fg-subtle">Records something that already happened. This does not place an order. Currency: {ccy} only; no conversion.{fields === "split" ? " The cost basis stays. If the broker paid a fraction in cash, also record a sell of that fraction." : ""}</p>
      </div>
      {err ? <p role="alert" className="col-span-2 m-0 text-xs text-negative-fg lg:col-span-4" data-testid="tx-error">{err}</p> : null}
      {ok ? <p role="status" className="col-span-2 m-0 text-xs text-positive-fg lg:col-span-4" data-testid="tx-ok">{ok}</p> : null}
    </form>
  );
}

function ValuationForm({ view, today, onDone }: { view: PortfolioView; today: string; onDone: () => void }) {
  const open = view.snapshot.holdings;
  const [inst, setInst] = useState(""); const [price, setPrice] = useState(""); const [asOf, setAsOf] = useState(today);
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  if (open.length === 0) return <p className="m-0 text-xs text-fg-subtle">Open positions appear here so you can enter a price for each.</p>;
  return (
    <form className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="valuation-form" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      if (!inst) return setErr("Choose a holding.");
      if (!/^\d{1,16}(\.\d{1,8})?$/.test(price) || Number(price) <= 0) return setErr("Enter a positive price.");
      setBusy(true);
      const r = await post({ action: "record_valuation", portfolio_id: view.portfolio.portfolio_id, instrument_id: inst, price, as_of: asOf, idempotency_key: newIdempotencyKey() });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      setPrice(""); onDone();
    }}>
      <Label text="Holding"><select className={field} value={inst} onChange={(e) => setInst(e.target.value)} data-testid="val-instrument"><option value="">Select…</option>{open.map((h) => <option key={h.instrument_id} value={h.instrument_id}>{h.symbol}</option>)}</select></Label>
      <Label text={`Price (${view.portfolio.base_currency})`}><input className={field} inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} data-testid="val-price" /></Label>
      <Label text="As of"><input className={field} type="date" max={today} value={asOf} onChange={(e) => setAsOf(e.target.value)} /></Label>
      <div className="flex items-end"><button className={ghost} disabled={busy} type="submit" data-testid="val-submit">Save user-provided price</button></div>
      {err ? <p role="alert" className="col-span-2 m-0 text-xs text-negative-fg lg:col-span-4">{err}</p> : null}
    </form>
  );
}

function Allocation({ view }: { view: PortfolioView }) {
  const s = view.snapshot;
  if (!s.allocation) return <StateNotice tone="warning" title="Allocation unavailable"><span data-testid="allocation-unavailable">{reasonLabel(s.allocation_unavailable_reason)}</span></StateNotice>;
  return (
    <div data-testid="allocation">
      <svg className="block h-4 w-full rounded border border-line" viewBox="0 0 100 4" preserveAspectRatio="none" role="img" aria-label="Portfolio allocation by weight">
        {s.allocation.map((a, i) => {
          const w = Math.max(0, Number(a.weight)) * 100;
          const at = s.allocation!.slice(0, i).reduce((sum, p) => sum + Math.max(0, Number(p.weight)) * 100, 0);
          return <rect key={a.asset_id} x={at} y={0} width={w} height={4} className={SWATCH_FILL[i % SWATCH_FILL.length]}><title>{`${a.label} ${formatPercent(a.weight) ?? ""}`}</title></rect>;
        })}
      </svg>
      <ul className="m-0 mt-3 grid list-none gap-1 p-0 text-xs">
        {s.allocation.map((a, i) => (
          <li key={a.asset_id} className="flex items-center justify-between gap-2" data-testid={`alloc-${a.asset_id}`}>
            <span className="flex items-center gap-2"><span aria-hidden className={`inline-block h-2.5 w-2.5 rounded-sm ${SWATCH[i % SWATCH.length]}`} />{a.label}</span>
            <span className="num">{(formatPercent(a.weight, 2) ?? "").replace("+", "")}</span>
          </li>
        ))}
      </ul>
      {s.concentration ? (
        <dl className="m-0 mt-3 grid grid-cols-2 gap-2 text-xs" data-testid="concentration">
          <div><dt className="text-fg-subtle">Largest position</dt><dd className="num m-0">{s.concentration.top1_asset} {(formatPercent(s.concentration.top1_weight) ?? "").replace("+", "")}</dd></div>
          <div><dt className="text-fg-subtle">Top 3</dt><dd className="num m-0">{(formatPercent(s.concentration.top3_weight) ?? "").replace("+", "")}</dd></div>
          <div><dt className="text-fg-subtle">Effective holdings</dt><dd className="num m-0">{formatRatio(s.concentration.effective_holdings)}</dd></div>
          <div><dt className="text-fg-subtle">HHI</dt><dd className="num m-0">{formatRatio(s.concentration.herfindahl, 4)}</dd></div>
        </dl>
      ) : null}
    </div>
  );
}

function HoldingsTable({ view }: { view: PortfolioView }) {
  const { holdings } = view.snapshot; const ccy = view.portfolio.base_currency;
  if (holdings.length === 0) return <p className="m-0 text-sm text-fg-subtle" data-testid="holdings-empty">No open positions.</p>;
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Holdings">
      <table className="data-table w-full min-w-[46rem] whitespace-nowrap text-sm" data-testid="holdings-table">
        <thead><tr><th scope="col">Instrument</th><th scope="col" className="text-right">Qty</th><th scope="col" className="text-right">Avg cost</th><th scope="col" className="text-right">Cost basis</th><th scope="col" className="text-right">Price (user)</th><th scope="col" className="text-right">Market value</th><th scope="col" className="text-right">Unrealized P/L</th><th scope="col" className="text-right">Weight</th></tr></thead>
        <tbody>
          {holdings.map((h: PortfolioHolding) => (
            <tr key={h.instrument_id} data-testid={`holding-${h.symbol}`}>
              <th scope="row" className="text-left font-semibold">{h.symbol}</th>
              <td className="num text-right">{formatRatio(h.quantity, 4)}</td>
              <td className="num text-right">{formatRatio(h.average_cost, 4)}</td>
              <td className="num text-right">{formatRatio(h.cost_basis)}</td>
              <td className="num text-right">{h.price ? <>{formatPrice(h.price)} <span className="rounded border border-warning/40 px-1 text-2xs text-warning-fg" title={`User-provided, unverified; as of ${h.price_as_of}`}>unverified</span></> : <span className="text-fg-subtle">{view.snapshot.prices_before_split.includes(h.instrument_id) ? "Older than the split" : "Not entered"}</span>}</td>
              <td className="num text-right">{h.market_value ? formatRatio(h.market_value) : <span className="text-fg-subtle">Unavailable</span>}</td>
              <td className={`num text-right ${pnlClass(h.unrealized_pnl)}`}>{h.unrealized_pnl ? <>{formatRatio(h.unrealized_pnl)}{h.unrealized_pnl_pct ? ` (${formatPercent(h.unrealized_pnl_pct)})` : ""}</> : <span className="text-fg-subtle">Unavailable</span>}</td>
              <td className="num text-right">{h.weight ? (formatPercent(h.weight) ?? "").replace("+", "") : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="m-0 mt-2 text-2xs text-fg-subtle">Amounts in {ccy}. Cost basis: weighted average, fees capitalised into the buy cost and deducted from sale proceeds.</p>
    </div>
  );
}

function History({ view, onDone }: { view: PortfolioView; onDone: () => void }) {
  const [target, setTarget] = useState<string | null>(null); const [reason, setReason] = useState(""); const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const rows = view.transactions;
  if (rows.length === 0) return <p className="m-0 text-sm text-fg-subtle">No transactions recorded.</p>;
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Transaction history">
      <table className="data-table w-full min-w-[46rem] whitespace-nowrap text-sm" data-testid="history-table">
        <thead><tr><th scope="col">Date</th><th scope="col">Type</th><th scope="col">Instrument</th><th scope="col" className="text-right">Qty</th><th scope="col" className="text-right">Price</th><th scope="col" className="text-right">Fee</th><th scope="col" className="text-right">Amount</th><th scope="col">Status</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>
          {rows.map((t: PortfolioTransaction) => (
            <React.Fragment key={t.transaction_id}>
              <tr className={t.status === "VOIDED" ? "opacity-60" : ""} data-testid={`tx-${t.transaction_type}`}>
                <td className="num">{t.trade_date}</td><td>{t.transaction_type}{t.split_new ? ` ${t.split_new}:${t.split_old}` : ""}</td><td>{t.symbol ?? "—"}</td>
                <td className="num text-right">{t.quantity ? formatRatio(t.quantity, 4) : "—"}</td>
                <td className="num text-right">{t.price ? formatPrice(t.price) : "—"}</td>
                <td className="num text-right">{formatRatio(t.fee)}</td>
                <td className="num text-right">{t.amount ? formatRatio(t.amount) : "—"}</td>
                <td>{t.status === "VOIDED" ? <span title={t.void_reason ?? ""}>Voided: {t.void_reason}</span> : t.corrects_transaction_id ? "Correction" : "Active"}</td>
                <td>{t.status === "ACTIVE" ? <button className="ui cursor-pointer border-0 bg-transparent p-0 text-xs text-accent-fg underline" onClick={() => { setTarget(t.transaction_id); setErr(null); }}>Void</button> : null}</td>
              </tr>
              {target === t.transaction_id ? (
                <tr><td colSpan={9}>
                  <form className="flex flex-wrap items-end gap-2" onSubmit={async (e) => {
                    e.preventDefault(); setErr(null);
                    if (!reason.trim()) return setErr("A reason is required; the original row is kept in the history.");
                    setBusy(true);
                    const r = await post({ action: "void_transaction", portfolio_id: view.portfolio.portfolio_id, transaction_id: t.transaction_id, reason: reason.trim(), idempotency_key: newIdempotencyKey() });
                    setBusy(false);
                    if (!r.ok) return setErr(r.message);
                    setTarget(null); setReason(""); onDone();
                  }}>
                    <Label text="Reason for voiding"><input className={field} value={reason} onChange={(e) => setReason(e.target.value)} data-testid="void-reason" /></Label>
                    <button className={ghost} disabled={busy} type="submit" data-testid="void-submit">Void transaction</button>
                    <button className={ghost} type="button" onClick={() => setTarget(null)}>Cancel</button>
                    <span className="text-2xs text-fg-subtle">To correct a value: void it, then record the corrected transaction.</span>
                    {err ? <span role="alert" className="text-xs text-negative-fg">{err}</span> : null}
                  </form>
                </td></tr>
              ) : null}
            </React.Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PortfolioWorkspace({ portfolios, selectedId, view, viewProblem, instruments, today }: {
  portfolios: PortfolioSummary[]; selectedId: string | null; view: PortfolioView | null; viewProblem: string | null; instruments: Instrument[]; today: string;
}) {
  const router = useRouter();
  const refresh = () => router.refresh();
  const go = (id: string) => { router.push(`/portfolios?selected=${encodeURIComponent(id)}`); router.refresh(); };
  const s = view?.snapshot; const ccy = view?.portfolio.base_currency ?? "";
  return (
    <div className="grid gap-4">
      <Panel title="Portfolio" actions={portfolios.length > 0 ? (
        <select aria-label="Select portfolio" className={`${field} w-56`} value={selectedId ?? ""} onChange={(e) => go(e.target.value)} data-testid="portfolio-select">
          {portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id}>{p.name} ({p.base_currency})</option>)}
        </select>) : null}>
        {portfolios.length === 0 ? <p className="mt-0 text-sm text-fg-muted" data-testid="portfolio-empty">No portfolio yet. Create one and choose its base currency explicitly; every amount is kept in that currency and nothing is converted.</p> : null}
        <details open={portfolios.length === 0}><summary className="cursor-pointer text-sm text-accent-fg">New portfolio</summary><div className="mt-3"><CreatePortfolio onDone={go} /></div></details>
      </Panel>
      {viewProblem ? <StateNotice tone="warning" title="Portfolio evidence unavailable">{viewProblem}</StateNotice> : null}
      {view && s ? (
        <>
          <Panel title={`Overview · ${view.portfolio.name}`} description={valuationStatusText(s.valuation_status)} data-testid="overview">
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-6">
              <Metric label="Total value" value={s.total_value ? money(s.total_value, ccy) : "Unavailable"} hint={s.total_value ? "Cash + user-priced holdings" : "Needs a price for every holding"} />
              <Metric label="Cash" value={money(s.cash, ccy)} />
              <Metric label="Net contributions" value={money(s.net_contributions, ccy)} />
              <Metric label="Cost basis" value={money(s.holdings_cost_basis, ccy)} />
              <Metric label="Realized P/L" value={<span className={pnlClass(s.realized_pnl)}>{money(s.realized_pnl, ccy)}</span>} />
              <Metric label="Unrealized P/L" value={s.unrealized_pnl ? <span className={pnlClass(s.unrealized_pnl)}>{money(s.unrealized_pnl, ccy)}</span> : "Unavailable"} />
              <Metric label="Total P/L" value={s.total_pnl ? <span className={pnlClass(s.total_pnl)}>{money(s.total_pnl, ccy)}</span> : "Unavailable"} hint="Realized, unrealized and income, less account fees" />
              <Metric label="Dividends" value={money(s.dividends_received, ccy)} />
              <Metric label="Interest" value={money(s.interest_received, ccy)} />
              <Metric label="Fees paid" value={money(s.total_fees, ccy)} hint={signOf(s.account_fees) === "positive" ? `Of which account fees: ${formatRatio(s.account_fees)}` : undefined} />
            </div>
            <p className="m-0 mt-3 text-2xs text-fg-subtle" data-testid="evidence-note">Transactions and prices are entered by you and are not broker- or market-verified. Verified market data: not connected. Time-weighted return, drawdown and volatility: unavailable without verified valuation history.</p>
          </Panel>
          <div className="grid gap-4 xl:grid-cols-[2fr_1fr]">
            <Panel title="Holdings" bodyClassName="p-0 sm:p-4"><HoldingsTable view={view} /></Panel>
            <Panel title="Allocation & concentration"><Allocation view={view} /></Panel>
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <Panel title="Record a completed transaction"><TransactionForm view={view} instruments={instruments} today={today} onDone={refresh} /></Panel>
            <Panel title="Manual prices" description="User-provided and unverified; used only to value holdings."><ValuationForm view={view} today={today} onDone={refresh} /></Panel>
          </div>
          <Panel title="Transaction history" description="Append-only. A void keeps the original row and its reason."><History view={view} onDone={refresh} /></Panel>
        </>
      ) : null}
    </div>
  );
}
