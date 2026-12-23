"use client";

import React, { useId, useState } from "react";
import { buttonClass } from "../ui/button";
import { cn } from "../../lib/cn";
import { formatRatio } from "../../lib/format-decimal";
import { codeWords } from "../../lib/status-language";
import { TRANSACTION_TYPES, buildTransactionPayload, fieldsOf, newIdempotencyKey, refusalText, tradeTotal, type PortfolioHolding, type PortfolioView, type TradeForm } from "../../lib/personal-portfolio";

/**
 * The write forms of the portfolio page. Every one records something that already happened or a price the
 * person typed; none reaches a broker. Values are sent as the decimal text that was entered.
 */
export type Instrument = { instrument_id: string; symbol: string; instrument_type: string; currency: string };

export async function post(body: Record<string, unknown>): Promise<{ ok: true; json: Record<string, unknown> } | { ok: false; message: string }> {
  try {
    const response = await fetch("/api/personal-portfolios", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const json = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    if (response.ok) return { ok: true, json };
    return { ok: false, message: refusalText(json.detail, body.action === "void_transaction") };
  } catch { return { ok: false, message: "The portfolio service did not answer. Nothing was confirmed as saved; check the history before trying again." }; }
}

export const INPUT = "ui h-9 w-full rounded-md border border-line bg-surface px-2.5 text-sm text-fg";

export function Field({ label, hint, className, children }: { label: string; hint?: string; className?: string; children: React.ReactNode }) {
  return (
    <label className={cn("ui flex min-w-0 flex-col gap-1 text-xs font-medium text-fg-muted", className)}>
      {label}
      {children}
      {hint ? <span className="font-normal text-fg-subtle">{hint}</span> : null}
    </label>
  );
}

export function Problem({ children, testId }: { children: string | null; testId?: string }) {
  return children ? <p role="alert" className="ui m-0 text-sm text-negative-fg" data-testid={testId}>{children}</p> : null;
}

export function CreatePortfolio({ onDone, onCancel }: { onDone: (id: string) => void; onCancel?: () => void }) {
  const [name, setName] = useState(""); const [ccy, setCcy] = useState(""); const [err, setErr] = useState<string | null>(null);
  const [key] = useState(newIdempotencyKey);
  const [busy, setBusy] = useState(false);
  return (
    <form className="flex max-w-xl flex-col gap-4" data-testid="create-portfolio-form" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      if (!name.trim()) return setErr("Enter a portfolio name.");
      if (!/^[A-Z]{3}$/.test(ccy)) return setErr("Choose the base currency: three letters, such as USD.");
      setBusy(true);
      const r = await post({ action: "create_portfolio", name: name.trim(), base_currency: ccy, idempotency_key: key });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      onDone(String(r.json.portfolio_id));
    }}>
      <div className="grid gap-4 sm:grid-cols-[1fr_10rem]">
        <Field label="Portfolio name"><input className={INPUT} value={name} maxLength={120} placeholder="Long-term savings" onChange={(e) => setName(e.target.value)} data-testid="portfolio-name" /></Field>
        <Field label="Base currency"><input className={INPUT} value={ccy} maxLength={3} placeholder="USD" onChange={(e) => setCcy(e.target.value.toUpperCase())} data-testid="portfolio-currency" /></Field>
      </div>
      <p className="ui m-0 text-xs text-fg-muted">Every amount is kept in this currency. It cannot be changed later. For money in another currency, create another portfolio.</p>
      <Problem testId="create-error">{err}</Problem>
      <div className="flex gap-2">
        <button className={buttonClass({ variant: "primary" })} disabled={busy} type="submit" data-testid="create-portfolio">{busy ? "Creating…" : "Create portfolio"}</button>
        {onCancel ? <button className={buttonClass()} type="button" onClick={onCancel}>Cancel</button> : null}
      </div>
    </form>
  );
}

export function TransactionForm({ view, instruments, today, onDone }: { view: PortfolioView; instruments: Instrument[]; today: string; onDone: () => void }) {
  // Buying needs cash first, so an empty portfolio starts with a deposit.
  const first = view.transactions.length === 0 ? "DEPOSIT" : "BUY";
  const empty: TradeForm = { transaction_type: first, trade_date: today, instrument_id: "", quantity: "", price: "", fee: "", amount: "", note: "", split_new: "", split_old: "" };
  const [form, setForm] = useState<TradeForm>(empty); const [err, setErr] = useState<string | null>(null);
  const [key, setKey] = useState(newIdempotencyKey); const [busy, setBusy] = useState(false); const [ok, setOk] = useState<string | null>(null);
  const group = useId();
  const ccy = view.portfolio.base_currency;
  const type = form.transaction_type;
  const fields = fieldsOf(type);
  const held = new Set(view.snapshot.holdings.map((h) => h.instrument_id));
  // A dividend or a split can be entered late, for something that has been sold since.
  const traded = new Set(view.transactions.filter((t) => t.status === "ACTIVE").map((t) => t.instrument_id));
  const offered = (of: string, id: string) => (of === "SELL" ? held.has(id) : of === "BUY" || traded.has(id));
  const eligible = instruments.filter((i) => i.currency === ccy && offered(type, i.instrument_id));
  const total = fields === "trade" ? tradeTotal(type, form.quantity, form.price, form.fee) : null;
  const set = (k: keyof TradeForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => { setOk(null); setForm({ ...form, [k]: e.target.value }); };
  return (
    <form className="flex flex-col gap-4" data-testid="transaction-form" onSubmit={async (e) => {
      e.preventDefault(); setErr(null); setOk(null);
      const built = buildTransactionPayload(form, today);
      if ("error" in built) return setErr(built.error);
      setBusy(true);
      const r = await post({ action: "record_transaction", portfolio_id: view.portfolio.portfolio_id, ...built.payload, idempotency_key: key });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      setOk(r.json.replayed ? "This was already recorded, so nothing was added." : "Recorded.");
      setForm({ ...empty, transaction_type: type, trade_date: form.trade_date }); setKey(newIdempotencyKey()); onDone();
    }}>
      <fieldset className="ui m-0 min-w-0 border-0 p-0">
        <legend className="ui mb-1 p-0 text-xs font-medium text-fg-muted">What happened</legend>
        <div className="inline-flex flex-wrap gap-1 rounded-md bg-surface-2 p-1">
          {TRANSACTION_TYPES.map(({ type: value, label }) => (
            <label key={value} data-testid={`tx-type-${value}`} className="ui cursor-pointer rounded-sm px-3 py-1 text-sm font-medium text-fg-muted hover:text-fg has-[:checked]:bg-surface has-[:checked]:text-fg has-[:checked]:shadow-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-1 has-[:focus-visible]:outline-accent">
              <input type="radio" className="sr-only" name={`${group}-type`} value={value} checked={type === value}
                onChange={() => { setOk(null); setErr(null); setForm({ ...form, transaction_type: value, instrument_id: offered(value, form.instrument_id) ? form.instrument_id : "" }); }} />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="grid grid-cols-2 gap-x-4 gap-y-3 md:grid-cols-3 xl:grid-cols-6">
        <Field label="Date"><input className={INPUT} type="date" max={today} value={form.trade_date} onChange={set("trade_date")} data-testid="tx-date" /></Field>
        {fields !== "cash" ? (
          <Field label="Instrument">
            <select className={INPUT} value={form.instrument_id} onChange={set("instrument_id")} data-testid="tx-instrument">
              <option value="">Choose</option>
              {eligible.map((i) => <option key={i.instrument_id} value={i.instrument_id}>{i.symbol} ({codeWords(i.instrument_type)})</option>)}
            </select>
          </Field>
        ) : null}
        {fields === "cash" || fields === "dividend" ? (
          <Field label={fields === "dividend" ? `Amount received (${ccy})` : `Amount (${ccy})`}><input className={INPUT} inputMode="decimal" value={form.amount} onChange={set("amount")} data-testid="tx-amount" /></Field>
        ) : fields === "split" ? (
          <>
            <Field label="New shares"><input className={INPUT} inputMode="numeric" value={form.split_new} placeholder="4" onChange={set("split_new")} data-testid="tx-split-new" /></Field>
            <Field label="For old shares"><input className={INPUT} inputMode="numeric" value={form.split_old} placeholder="1" onChange={set("split_old")} data-testid="tx-split-old" /></Field>
          </>
        ) : (
          <>
            <Field label="Quantity"><input className={INPUT} inputMode="decimal" value={form.quantity} onChange={set("quantity")} data-testid="tx-quantity" /></Field>
            <Field label={`Price each (${ccy})`}><input className={INPUT} inputMode="decimal" value={form.price} onChange={set("price")} data-testid="tx-price" /></Field>
            <Field label={`Fee (${ccy})`}><input className={INPUT} inputMode="decimal" value={form.fee} placeholder="0" onChange={set("fee")} data-testid="tx-fee" /></Field>
          </>
        )}
        <Field label="Note (optional)"><input className={INPUT} value={form.note} maxLength={500} onChange={set("note")} data-testid="tx-note" /></Field>
      </div>
      {fields === "dividend" ? <p className="ui m-0 text-xs text-fg-muted">Enter what reached the account, after any tax that was withheld.</p> : null}
      {fields === "split" ? <p className="ui m-0 text-xs text-fg-muted">The quantity changes and the total cost stays. If a fraction was paid out in cash, also record a sale of that fraction.</p> : null}
      {fields !== "cash" && eligible.length === 0 ? (
        <p className="ui m-0 text-sm text-fg-muted">{type === "SELL" ? "You have nothing to sell in this portfolio." : type !== "BUY" ? "Record a purchase first." : `No stock or fund priced in ${ccy} is on file, so a purchase cannot be recorded yet.`}</p>
      ) : null}
      <Problem testId="tx-error">{err}</Problem>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button className={buttonClass({ variant: "primary" })} disabled={busy} type="submit" data-testid="tx-submit">{busy ? "Saving…" : "Save transaction"}</button>
        {total !== null ? <p className="ui num m-0 text-sm text-fg" data-testid="tx-total">{type === "SELL" ? "You receive" : "Total cost"} {formatRatio(total)} {ccy}{form.fee.trim() ? ", fee included" : ""}</p> : null}
        {ok ? <p role="status" className="ui m-0 text-sm text-positive-fg" data-testid="tx-ok">{ok}</p> : null}
        <p className="ui m-0 text-xs text-fg-muted">Record only what already happened. This does not place an order.</p>
      </div>
    </form>
  );
}

/** A price the person types for one holding. It stays labelled as theirs. */
export function PriceForm({ view, holding, today, onDone, onCancel }: { view: PortfolioView; holding: PortfolioHolding; today: string; onDone: () => void; onCancel: () => void }) {
  const [price, setPrice] = useState(""); const [asOf, setAsOf] = useState(today);
  const [key] = useState(newIdempotencyKey);
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  return (
    <form className="flex flex-wrap items-end gap-3 whitespace-normal py-1" data-testid="valuation-form" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      if (!/^\d{1,16}(\.\d{1,8})?$/.test(price.trim()) || Number(price) <= 0) return setErr("Enter a positive price.");
      if (!asOf || asOf > today) return setErr("Enter the date of the price. It cannot be in the future.");
      setBusy(true);
      const r = await post({ action: "record_valuation", portfolio_id: view.portfolio.portfolio_id, instrument_id: holding.instrument_id, price: price.trim(), as_of: asOf, idempotency_key: key });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      onDone();
    }}>
      <Field label={`${holding.symbol} price (${view.portfolio.base_currency})`} className="w-36"><input autoFocus className={INPUT} inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} data-testid="val-price" /></Field>
      <Field label="Price date" className="w-40"><input className={INPUT} type="date" max={today} value={asOf} onChange={(e) => setAsOf(e.target.value)} /></Field>
      <button className={buttonClass({ variant: "primary", size: "md" })} disabled={busy} type="submit" data-testid="val-submit">{busy ? "Saving…" : "Save price"}</button>
      <button className={buttonClass({ size: "md" })} type="button" onClick={onCancel}>Cancel</button>
      <Problem testId="val-error">{err}</Problem>
    </form>
  );
}

export function VoidForm({ view, transactionId, onDone, onCancel }: { view: PortfolioView; transactionId: string; onDone: () => void; onCancel: () => void }) {
  const [reason, setReason] = useState(""); const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const [key] = useState(newIdempotencyKey);
  return (
    <form className="flex flex-col gap-2 whitespace-normal py-1" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      if (!reason.trim()) return setErr("A reason is required. The original row stays in the history.");
      setBusy(true);
      const r = await post({ action: "void_transaction", portfolio_id: view.portfolio.portfolio_id, transaction_id: transactionId, reason: reason.trim(), idempotency_key: key });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      onDone();
    }}>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Why is this wrong?" className="w-64"><input autoFocus className={INPUT} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} data-testid="void-reason" /></Field>
        <button className={buttonClass({ variant: "primary", size: "md" })} disabled={busy} type="submit" data-testid="void-submit">{busy ? "Saving…" : "Void transaction"}</button>
        <button className={buttonClass({ size: "md" })} type="button" onClick={onCancel}>Cancel</button>
      </div>
      <p className="ui m-0 text-xs text-fg-muted">To correct a value, void the row and then record it again.</p>
      <Problem>{err}</Problem>
    </form>
  );
}
