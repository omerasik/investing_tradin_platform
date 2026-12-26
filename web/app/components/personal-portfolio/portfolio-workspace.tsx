"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { DataTable } from "../data-table";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { buttonClass } from "../ui/button";
import { Term } from "../ui/tip";
import { cn } from "../../lib/cn";
import { formatPercent, formatPrice, formatRatio, formatShare, readableTimestamp, signOf, trimDecimal } from "../../lib/format-decimal";
import { codeWords } from "../../lib/status-language";
import { RECORDED_CLOSE, TRANSACTION_TYPES, reasonLabel, tradeTotal, type PortfolioSummary, type PortfolioView } from "../../lib/personal-portfolio";
import type { PortfolioPerformance } from "../../lib/portfolio-performance";
import { PortfolioPerformancePanel } from "./portfolio-performance";
import { PortfolioRiskPanel } from "./portfolio-risk";
import { CreatePortfolio, PriceForm, TransactionForm, VoidForm, type Instrument } from "./portfolio-forms";

const typeLabel = (type: string) => TRANSACTION_TYPES.find((t) => t.type === type)?.label ?? codeWords(type);
const day = (value: string | null) => (value ? readableTimestamp(`${value.slice(0, 10)}T00:00:00Z`)?.text ?? value : "");
const na = (text = "Not available") => <span className="text-fg-muted">{text}</span>;

/** A gain or a loss: sign first, colour second, the exact value in the tooltip. */
function Gain({ value, fraction, missing }: { value: string | null; fraction?: string | null; missing?: string }) {
  const sign = signOf(value);
  if (value === null || sign === null) return na(missing);
  return (
    <span className={cn("num whitespace-nowrap", sign === "positive" ? "text-up" : sign === "negative" ? "text-down" : "text-fg")} title={value}>
      {sign === "positive" ? "+" : ""}{formatRatio(value)}{fraction ? <span className="ml-1.5 text-xs">{formatPercent(fraction)}</span> : null}
    </span>
  );
}

function Amount({ value }: { value: string }) {
  return <span className="num whitespace-nowrap" title={value}>{formatRatio(value)}</span>;
}

function Overview({ view }: { view: PortfolioView }) {
  const s = view.snapshot;
  const earned = view.money_weighted_return;
  const recorded = view.recorded_prices;
  const usesRecorded = s.holdings.some((h) => h.price_source === RECORDED_CLOSE);
  const missing = s.holdings.filter((h) => h.price === null).map((h) => h.symbol);
  const facts: { label: React.ReactNode; value: React.ReactNode }[] = [
    { label: "Cash", value: <Amount value={s.cash} /> },
    { label: "Paid in, less withdrawals", value: <Amount value={s.net_contributions} /> },
    { label: <Term id="cost-basis">Cost of holdings</Term>, value: <Amount value={s.holdings_cost_basis} /> },
    { label: "Gain on holdings", value: <Gain value={s.unrealized_pnl} missing="Needs prices" /> },
    { label: <Term id="realized-pnl">Gain on sales</Term>, value: <Gain value={s.realized_pnl} /> },
    { label: "Dividends", value: <Amount value={s.dividends_received} /> },
    { label: "Interest", value: <Amount value={s.interest_received} /> },
    { label: "Fees paid", value: <><Amount value={s.total_fees} />{signOf(s.account_fees) === "positive" ? <span className="block text-xs font-normal text-fg-muted">{formatRatio(s.account_fees)} for the account</span> : null}</> },
  ];
  return (
    <section aria-label="Overview" data-testid="overview" className="ui rounded-lg border border-line bg-surface">
      <div className="flex flex-wrap items-end gap-x-10 gap-y-4 px-5 pb-4 pt-5">
        <div>
          <p className="ui m-0 text-sm text-fg-muted">Total value</p>
          {s.total_value !== null ? (
            <p className="ui num m-0 mt-1 text-2xl font-semibold text-fg" title={s.total_value}>{formatRatio(s.total_value)} <span className="text-base font-medium text-fg-muted">{s.base_currency}</span></p>
          ) : <p className="ui m-0 mt-1 text-lg font-semibold text-fg">Needs {missing.length === 1 ? "one more price" : `${missing.length} more prices`}</p>}
        </div>
        <div>
          <p className="ui m-0 text-sm text-fg-muted">Total gain or loss</p>
          <p className="ui m-0 mt-1 text-lg font-semibold"><Gain value={s.total_pnl} missing="Needs prices" /></p>
        </div>
        <div className="max-w-xs" data-testid="money-return">
          <p className="ui m-0 text-sm text-fg-muted"><Term id="money-weighted-return">Return on your money</Term></p>
          {earned.period_return !== null ? (
            <p className="ui m-0 mt-1 text-lg font-semibold" title={`${earned.period_return} from ${earned.start} to ${earned.end}`}>
              <span className={cn("num", signOf(earned.period_return) === "positive" ? "text-up" : signOf(earned.period_return) === "negative" ? "text-down" : "text-fg")}>{formatPercent(earned.period_return)}</span>
              <span className="ml-2 text-xs font-normal text-fg-muted">{earned.annual_return !== null ? `${formatPercent(earned.annual_return)} a year, ` : ""}{day(earned.start)} to {day(earned.end)}</span>
            </p>
          ) : <p className="ui m-0 mt-1 text-sm text-fg-muted" title={earned.unavailable_reason ?? undefined}>{reasonLabel(earned.unavailable_reason)}</p>}
        </div>
      </div>
      {missing.length > 0 ? (
        <p className="ui m-0 px-5 pb-4 text-sm text-fg-muted">Enter a price for {missing.slice(0, 5).join(", ")}{missing.length > 5 ? ` and ${missing.length - 5} more` : ""} under Holdings to see what the portfolio is worth.</p>
      ) : null}
      {recorded?.problems.length ? (
        <p className="ui m-0 px-5 pb-4 text-sm text-fg-muted" data-testid="recorded-split">The recorded price of {recorded.problems.map((p) => p.symbol).join(", ")} is not used: your entries and the price source know different splits. See How it went below.</p>
      ) : null}
      <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-3 border-t border-line-subtle px-5 py-4 md:grid-cols-4">
        {facts.map((fact, index) => (
          <div key={index} className="min-w-0"><dt className="ui text-xs text-fg-muted">{fact.label}</dt><dd className="ui m-0 mt-0.5 text-sm font-medium text-fg">{fact.value}</dd></div>
        ))}
      </dl>
      <p className="ui m-0 border-t border-line-subtle px-5 py-2.5 text-xs text-fg-muted" data-testid="evidence-note">
        Amounts in {s.base_currency}. You entered these transactions{usesRecorded && recorded
          ? `. Prices marked recorded are the closes of ${day(recorded.last)} from ${recorded.provider}${recorded.invented ? " (invented)" : ""}, not live prices`
          : " and prices"}; they are not broker- or market-verified.
      </p>
    </section>
  );
}

function Holdings({ view, today, onDone }: { view: PortfolioView; today: string; onDone: () => void }) {
  const [editing, setEditing] = useState<string | null>(null);
  const { holdings } = view.snapshot;
  const unpriced = <span className="text-fg-muted" title="Not known until every price it needs is entered"><span aria-hidden="true">–</span><span className="sr-only">Not known</span></span>;
  if (holdings.length === 0) return <p className="ui m-0 px-4 py-4 text-sm text-fg-muted" data-testid="holdings-empty">Nothing held right now. A recorded purchase appears here.</p>;
  return (
    <DataTable caption="Holdings" captionHidden testId="holdings-table" className="mb-0 rounded-none border-0">
      <thead><tr>
        <th scope="col">Instrument</th><th scope="col" className="!text-right">Quantity</th><th scope="col" className="!text-right">Price</th><th scope="col" className="!text-right">Value</th>
        <th scope="col" className="!text-right">Gain or loss</th><th scope="col" className="!text-right">Share</th><th scope="col" className="!text-right">Average cost</th><th scope="col" className="!text-right">Cost</th>
      </tr></thead>
      <tbody>
        {holdings.map((h) => (
          <React.Fragment key={h.instrument_id}>
            <tr data-testid={`holding-${h.symbol}`}>
              <th scope="row" className="font-semibold">{h.symbol}</th>
              <td className="num text-right">{trimDecimal(h.quantity)}</td>
              <td className="num whitespace-nowrap text-right">
                <span className="inline-flex items-center justify-end gap-2">
                  {h.price ? <span title={`${h.price}. ${h.price_source === RECORDED_CLOSE ? "Recorded close." : "Entered by you, unverified."}`}>{formatPrice(h.price)}<span className="block text-xs text-fg-muted">{day(h.price_as_of)}, {h.price_source === RECORDED_CLOSE ? "recorded" : "yours"}</span></span> : view.snapshot.prices_before_split.includes(h.instrument_id) ? <span className="text-xs text-fg-muted">Older than the split</span> : null}
                  <button type="button" className={buttonClass({ size: "xs" })} aria-expanded={editing === h.instrument_id} data-testid={`price-${h.symbol}`}
                    aria-label={`${h.price ? "Update the" : "Enter"} price of ${h.symbol}`} onClick={() => setEditing(editing === h.instrument_id ? null : h.instrument_id)}>{h.price ? "Update" : "Enter price"}</button>
                </span>
              </td>
              <td className="text-right">{h.market_value ? <Amount value={h.market_value} /> : unpriced}</td>
              <td className="text-right">{h.unrealized_pnl ? <Gain value={h.unrealized_pnl} fraction={h.unrealized_pnl_pct} /> : unpriced}</td>
              <td className="num text-right">{formatShare(h.weight) ?? unpriced}</td>
              <td className="num text-right" title={h.average_cost}>{formatPrice(h.average_cost)}</td>
              <td className="text-right"><Amount value={h.cost_basis} /></td>
            </tr>
            {editing === h.instrument_id ? (
              <tr><td colSpan={8} className="!bg-surface-inset"><PriceForm view={view} holding={h} today={today} onDone={() => { setEditing(null); onDone(); }} onCancel={() => setEditing(null)} /></td></tr>
            ) : null}
          </React.Fragment>
        ))}
      </tbody>
    </DataTable>
  );
}

/** Weights as ranked bars in one colour: length carries the value, so no colour needs decoding. */
function Allocation({ view }: { view: PortfolioView }) {
  const s = view.snapshot;
  if (!s.allocation) return <p className="ui m-0 text-sm text-fg-muted" data-testid="allocation-unavailable" title={s.allocation_unavailable_reason ?? undefined}>{reasonLabel(s.allocation_unavailable_reason)}</p>;
  const c = s.concentration;
  const largest = c ? s.allocation.find((row) => row.asset_id === c.top1_asset)?.label ?? c.top1_asset : null;
  return (
    <div data-testid="allocation">
      <ul className="ui m-0 flex list-none flex-col gap-3 p-0 text-sm">
        {s.allocation.map((row) => (
          <li key={row.asset_id} data-testid={`alloc-${row.asset_id}`}>
            <span className="flex justify-between gap-3"><span className="font-medium text-fg">{row.label}</span><span className="num text-fg" title={row.weight}>{formatShare(row.weight)}</span></span>
            <svg aria-hidden="true" className="mt-1 block h-1.5 w-full rounded-full bg-surface-3" viewBox="0 0 100 4" preserveAspectRatio="none">
              <rect x="0" y="0" height="4" width={Math.min(100, Math.max(0, Number(row.weight) * 100))} className={row.label === "Cash" ? "fill-fg-subtle" : "fill-accent"} />
            </svg>
          </li>
        ))}
      </ul>
      {c ? (
        <dl className="ui m-0 mt-5 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-line-subtle pt-4" data-testid="concentration">
          <div><dt className="ui text-xs text-fg-muted">Largest part</dt><dd className="ui num m-0 mt-0.5 text-sm text-fg">{largest}, {formatShare(c.top1_weight)}</dd></div>
          <div><dt className="ui text-xs text-fg-muted">Three largest together</dt><dd className="ui num m-0 mt-0.5 text-sm text-fg">{formatShare(c.top3_weight)}</dd></div>
          <div className="col-span-2"><dt className="ui text-xs text-fg-muted"><Term id="concentration" align="start">Spread</Term></dt><dd className="ui m-0 mt-0.5 text-sm text-fg" title={`Herfindahl index ${c.herfindahl}; ${c.calculation_version}`}>As spread out as <span className="num">{formatRatio(c.effective_holdings, 1)}</span> equal parts, cash included</dd></div>
        </dl>
      ) : null}
    </div>
  );
}

function History({ view, onDone }: { view: PortfolioView; onDone: () => void }) {
  const [target, setTarget] = useState<string | null>(null);
  const rows = view.transactions;
  if (rows.length === 0) return <p className="ui m-0 px-4 py-4 text-sm text-fg-muted">No transactions yet.</p>;
  const dash = <span aria-hidden="true" className="text-fg-subtle">–</span>;
  return (
    <DataTable caption="Transaction history" captionHidden testId="history-table" className="mb-0 rounded-none border-0">
      <thead><tr>
        <th scope="col">Date</th><th scope="col">Type</th><th scope="col">Instrument</th><th scope="col" className="!text-right">Quantity</th><th scope="col" className="!text-right">Price each</th>
        <th scope="col" className="!text-right">Fee</th><th scope="col" className="!text-right">Amount</th><th scope="col" className="!text-right">Cash after</th><th scope="col">Note</th><th scope="col"><span className="sr-only">Actions</span></th>
      </tr></thead>
      <tbody>
        {rows.map((t) => {
          const voided = t.status === "VOIDED";
          return (
            <React.Fragment key={t.transaction_id}>
              <tr className={voided ? "[&_.num]:line-through" : undefined} data-testid={`tx-${t.transaction_type}`} title={`Recorded ${readableTimestamp(t.recorded_at)?.text ?? t.recorded_at}`}>
                <td className="whitespace-nowrap">{day(t.trade_date)}</td>
                <td>{typeLabel(t.transaction_type)}{t.split_new ? ` ${t.split_new} for ${t.split_old}` : ""}</td>
                <td className="font-medium">{t.symbol ?? dash}</td>
                <td className="num text-right">{t.quantity ? trimDecimal(t.quantity) : dash}</td>
                <td className="num text-right">{t.price ? formatPrice(t.price) : dash}</td>
                <td className="num text-right">{t.price ? formatRatio(t.fee) : dash}</td>
                <td className="num text-right">{formatRatio(t.amount ?? tradeTotal(t.transaction_type, t.quantity ?? "", t.price ?? "", t.fee)) ?? dash}</td>
                <td className="num text-right">{t.cash_after ? formatRatio(t.cash_after) : dash}</td>
                <td className="min-w-40 text-fg-muted">{voided ? <><span className="badge badge-neutral mr-1.5">Voided</span><span translate="no">{t.void_reason}</span></> : <>{t.corrects_transaction_id ? <span className="badge badge-neutral mr-1.5">Correction</span> : null}<span translate="no">{t.note}</span></>}</td>
                <td className="cell-action">{voided ? null : <button type="button" className={buttonClass({ size: "xs", variant: "ghost" })} aria-expanded={target === t.transaction_id} onClick={() => setTarget(target === t.transaction_id ? null : t.transaction_id)}>Void</button>}</td>
              </tr>
              {target === t.transaction_id ? (
                <tr><td colSpan={10} className="!bg-surface-inset"><VoidForm view={view} transactionId={t.transaction_id} onDone={() => { setTarget(null); onDone(); }} onCancel={() => setTarget(null)} /></td></tr>
              ) : null}
            </React.Fragment>
          );
        })}
      </tbody>
    </DataTable>
  );
}

function Limits({ view, measured }: { view: PortfolioView; measured: string[] }) {
  const s = view.snapshot;
  return (
    <TechnicalDetails summary="How this is worked out, and what is missing">
      <ul className="m-0 flex list-disc flex-col gap-1 pl-4">
        <li>Cost is a weighted average. A purchase fee is part of the cost; a sale fee is taken from what you receive.</li>
        <li>Dividends, interest and account fees count in the total gain or loss. They never change the cost of a holding.</li>
        <li>Return on your money is the one steady rate that turns your deposits and withdrawals into today&apos;s value. A yearly rate is shown only after a full year.</li>
        <li>A split changes the quantity and keeps the cost. A price from before the split is not used after it.</li>
        <li>A price you enter is used only to value a holding. &quot;How it went&quot; never uses it: it takes recorded closing prices.</li>
        {s.unavailable_metrics.filter((m) => !measured.includes(m.metric)).map((m) => <li key={m.metric} title={m.reason}>{codeWords(m.metric)}: {reasonLabel(m.reason)}</li>)}
      </ul>
      <p className="mb-0 mt-2 text-xs">Method <code>{s.cost_basis_convention}</code>, evidence <code>{view.evidence_classification}</code></p>
    </TechnicalDetails>
  );
}

export function PortfolioWorkspace({ portfolios, selectedId, view, viewProblem, performance, performanceProblem, instruments, today }: {
  portfolios: PortfolioSummary[]; selectedId: string | null; view: PortfolioView | null; viewProblem: string | null;
  performance: PortfolioPerformance | null; performanceProblem: string | null; instruments: Instrument[]; today: string;
}) {
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  // A portfolio without transactions has one useful next step, so its form is already open.
  const [recording, setRecording] = useState<string | null>(null);
  const refresh = () => router.refresh();
  const go = (id: string) => { setCreating(false); router.push(`/portfolios?selected=${encodeURIComponent(id)}`); router.refresh(); };

  if (portfolios.length === 0) {
    return (
      <Panel title="Create your first portfolio" description="Then record a deposit and what you bought. You can keep several, for example one per account." data-testid="portfolio-empty">
        <CreatePortfolio onDone={go} />
      </Panel>
    );
  }
  const open = view !== null && (recording === view.portfolio.portfolio_id || view.transactions.length === 0);
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <select aria-label="Select portfolio" className="ui h-9 min-w-56 max-w-full rounded-md border border-line bg-surface px-2.5 text-sm font-medium text-fg" value={selectedId ?? ""} onChange={(e) => go(e.target.value)} data-testid="portfolio-select">
          {portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id} translate="no">{p.name} ({p.base_currency})</option>)}
        </select>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={buttonClass({ size: "md" })} aria-expanded={creating} onClick={() => setCreating(!creating)}>New portfolio</button>
          {view && view.transactions.length > 0 ? (
            <button type="button" className={buttonClass({ variant: "primary", size: "md" })} aria-expanded={open} data-testid="record-toggle" onClick={() => setRecording(open ? null : view.portfolio.portfolio_id)}><Plus aria-hidden="true" />Record transaction</button>
          ) : null}
        </div>
      </div>
      {creating ? <Panel title="New portfolio"><CreatePortfolio onDone={go} onCancel={() => setCreating(false)} /></Panel> : null}
      {viewProblem ? <StateNotice tone="warning" title="This portfolio could not be read" role="status">{viewProblem} Nothing was changed. Reload the page to try again.</StateNotice> : null}
      {view ? (
        <React.Fragment key={view.portfolio.portfolio_id}>
          {open ? (
            <Panel title={view.transactions.length === 0 ? "Start with a deposit" : "Record a transaction"} description={view.transactions.length === 0 ? "Add the money you put in, then record what you bought with it." : undefined}
              actions={view.transactions.length > 0 ? <button type="button" className={buttonClass({ size: "xs", variant: "ghost" })} onClick={() => setRecording(null)}>Close</button> : undefined}>
              <TransactionForm view={view} instruments={instruments} today={today} onDone={() => { setRecording(view.portfolio.portfolio_id); refresh(); }} />
            </Panel>
          ) : null}
          <Overview view={view} />
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_20rem]">
            <Panel title="Holdings" bodyClassName="p-0"><Holdings view={view} today={today} onDone={refresh} /></Panel>
            <Panel title={<Term id="allocation" align="start">Allocation</Term>}><Allocation view={view} /></Panel>
          </div>
          {view.transactions.length > 0 ? <PortfolioPerformancePanel result={performance} problem={performanceProblem} /> : null}
          {performance?.risk && view.transactions.length > 0 ? <PortfolioRiskPanel risk={performance.risk} /> : null}
          <Panel title="Transactions" description="Amount is what a trade cost or brought in after its fee. Nothing is ever deleted: a voided row stays, with its reason." bodyClassName="p-0"><History view={view} onDone={refresh} /></Panel>
          <Limits view={view} measured={[...(performance?.performance?.period_return != null ? ["time_weighted_return", "max_drawdown"] : []), ...(performance?.risk?.volatility != null ? ["volatility"] : [])]} />
        </React.Fragment>
      ) : null}
    </div>
  );
}
