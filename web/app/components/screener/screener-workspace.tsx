import React from "react";
import Link from "next/link";
import { X } from "lucide-react";
import { DataTable } from "../data-table";
import { OriginBadge } from "../browse";
import { Panel, TechnicalDetails } from "../ui/panel";
import { buttonClass } from "../ui/button";
import { Term } from "../ui/tip";
import { cn } from "../../lib/cn";
import { codeWords } from "../../lib/status-language";
import { formatCompactAmount, formatMultiple, percentText } from "../../lib/format-decimal";
import { classificationText, fundamentalsHref, reasonText } from "../../lib/fundamentals-workspace";
import {
  COLUMN_SETS, FILTER_OPERATORS, MAX_COMPARE, MAX_WATCHLIST, OPERATOR_SYMBOL, rowReasonText, screenerHref, toggleCompare, visibleMetrics, watchQuery,
  type ScreenerCell, type ScreenerMetricDef, type ScreenerQuery, type ScreenerRow, type ScreenerView,
} from "../../lib/research-screener";
import { SubstituteMark, SubstituteNotes } from "../fundamentals/substitute-note";
import { WatchButton } from "./watch-button";

// The company page opens at the same as-of day as the screen, so both show the same point-in-time evidence.
const fundamentalsUrl = (id: string, asOfDay: string | null) => fundamentalsHref(id, { basis: "annual", asOfDay });
const TERM: Record<string, string> = { pe_annual: "pe-ratio", operating_margin: "operating-margin", free_cash_flow: "free-cash-flow" };
const INPUT = "ui h-8 rounded-md border border-line bg-surface px-2.5 text-sm text-fg";
const LABEL = "ui flex flex-col gap-1 text-xs font-medium text-fg-muted";

function show(def: ScreenerMetricDef, cell: ScreenerCell): string | null {
  if (def.display === "percent") return percentText(def.metric_id, cell.value);
  if (def.display === "currency" || def.display === "currency_per_share") return formatCompactAmount(cell.value);
  return formatMultiple(cell.value);
}

export function MetricCell({ def, cell }: { def: ScreenerMetricDef; cell: ScreenerCell | undefined }) {
  if (!cell || cell.state !== "AVAILABLE") {
    const code = cell?.reasons[0] ?? "INPUT_MISSING";
    return <td className="num text-right"><span className="text-xs text-fg-muted" title={`${reasonText(code)} (${code})`}>Unavailable</span></td>;
  }
  const text = show(def, cell);
  if (text === null) return <td className="num text-right"><span className="text-xs text-fg-muted" title="Value is not finite">Unavailable</span></td>;
  const unit = def.display === "currency" || def.display === "currency_per_share" ? ` ${cell.currency ?? ""}` : "";
  return <td className="num whitespace-nowrap text-right" data-exact={cell.value ?? undefined} title={`Exact: ${cell.value}`}>{text}{unit}<SubstituteMark codes={cell.substitutes} /></td>;
}

function Conditions({ q, view }: { q: ScreenerQuery; view: ScreenerView }) {
  if (q.filters.length === 0) return null;
  const defs = new Map(view.metrics.map((m) => [m.metric_id, m]));
  return (
    <ul className="ui m-0 flex list-none flex-wrap gap-2 p-0" aria-label="Active filters" data-testid="active-filters">
      {q.filters.map((f) => {
        const [metric, op, value] = f.split(":");
        const def = defs.get(metric);
        const skipped = view.excluded_unavailable[f];
        return (
          <li key={f} title={f} className="ui inline-flex items-center gap-1.5 rounded-md border border-line bg-surface py-1 pl-2.5 pr-1 text-sm text-fg">
            {def?.label ?? metric} {OPERATOR_SYMBOL[op]} {(def?.display === "percent" ? percentText(metric, value)?.replace(/^\+/, "") : null) ?? value}
            {skipped ? <span className="text-xs text-fg-muted">({skipped} without data left out)</span> : null}
            <Link href={screenerHref({ ...q, filters: q.filters.filter((x) => x !== f), offset: 0 })} aria-label={`Remove filter ${def?.label ?? metric}`}
              className="ui grid size-6 place-items-center rounded-sm text-fg-muted hover:bg-surface-2 hover:text-fg"><X aria-hidden="true" className="size-3.5" /></Link>
          </li>
        );
      })}
    </ul>
  );
}

export function ScreenerControls({ q, metrics }: { q: ScreenerQuery; metrics: ScreenerMetricDef[] }) {
  return (
    <form method="get" action="/instruments/screener" className="ui mb-4 flex flex-wrap items-end gap-x-4 gap-y-3" data-testid="screener-form" aria-label="Screener filters">
      <label className={LABEL}>Search<input name="query" defaultValue={q.query} placeholder="Symbol or ID" maxLength={160} className={cn(INPUT, "w-44")} /></label>
      <label className={LABEL}>Type
        <select name="asset_class" defaultValue={q.assetClass} className={INPUT}>
          <option value="">Stocks and ETFs</option><option value="EQUITY">Stocks</option><option value="ETF">ETFs</option>
        </select>
      </label>
      <label className={LABEL}>As known on<input type="date" name="as_of_day" defaultValue={q.asOfDay ?? ""} title="Leave empty for the latest. A past day shows only what was known then (UTC)." className={INPUT} /></label>
      <fieldset className="ui m-0 min-w-0 border-0 p-0">
        <legend className="ui mb-1 p-0 text-xs font-medium text-fg-muted">Add a condition</legend>
        <span className="flex flex-wrap gap-1.5">
          <select name="nf_metric" defaultValue="" className={cn(INPUT, "max-w-52")} aria-label="Filter metric">
            <option value="">Choose a figure</option>
            {metrics.map((m) => <option key={m.metric_id} value={m.metric_id}>{m.label}</option>)}
          </select>
          <select name="nf_op" defaultValue="gte" className={INPUT} aria-label="Filter operator">
            {FILTER_OPERATORS.map((op) => <option key={op} value={op}>{OPERATOR_SYMBOL[op]}</option>)}
          </select>
          <input name="nf_value" inputMode="decimal" placeholder="0.15 = 15%" className={cn(INPUT, "w-28")} aria-label="Filter value (decimal; 0.15 = 15%)" />
        </span>
      </fieldset>
      {q.filters.map((f) => <input key={f} type="hidden" name="filter" value={f} />)}
      {q.sort !== "symbol:asc" ? <input type="hidden" name="sort" value={q.sort} /> : null}
      {q.compare.length ? <input type="hidden" name="compare" value={q.compare.join(",")} /> : null}
      {q.columns !== "key" ? <input type="hidden" name="columns" value={q.columns} /> : null}
      <span className="flex gap-2">
        <button type="submit" className={buttonClass({ variant: "primary" })} data-testid="screener-apply">Apply</button>
        <Link href="/instruments/screener" className={buttonClass()}>Reset</Link>
      </span>
    </form>
  );
}

const TAB = "ui inline-flex h-8 items-center rounded-md px-3 text-sm font-medium text-fg-muted no-underline hover:bg-surface-2 hover:text-fg aria-[current=true]:bg-surface-2 aria-[current=true]:text-fg";

/** Which companies and which figures the table shows. The watch list tab opens the watch list page. */
export function ScreenerViews({ q, watchedCount }: { q: ScreenerQuery; watchedCount: number }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b border-line-subtle px-3 py-2">
      {q.view === "watchlist" ? <p className="ui num m-0 px-1 text-sm text-fg-muted">{watchedCount} of {MAX_WATCHLIST} places used</p> : (
        <nav aria-label="Companies to show" className="flex gap-1">
          <Link href={screenerHref({ ...q, offset: 0 })} aria-current="true" data-testid="tab-universe" className={TAB}>All companies</Link>
          <Link href={screenerHref(watchQuery(q))} data-testid="tab-watchlist" className={TAB}>Watchlist ({watchedCount})</Link>
        </nav>
      )}
      <nav aria-label="Figures to show" className="scroll-thin flex max-w-full gap-1 overflow-x-auto">
        {COLUMN_SETS.map((set) => (
          <Link key={set.id} href={screenerHref({ ...q, columns: set.id })} scroll={false} aria-current={q.columns === set.id} className={cn(TAB, "shrink-0")}>{set.label}</Link>
        ))}
      </nav>
    </div>
  );
}

const arrow = (active: boolean, desc: boolean) => active ? <span aria-hidden="true">{desc ? " \u2193" : " \u2191"}</span> : null;

function SortHead({ q, def }: { q: ScreenerQuery; def: ScreenerMetricDef }) {
  const [key, dir] = q.sort.split(":");
  const active = key === def.metric_id;
  const next = active && dir === "desc" ? "asc" : "desc";
  return (
    <th scope="col" className="!text-right" aria-sort={active ? (dir === "desc" ? "descending" : "ascending") : "none"}>
      <Link href={screenerHref({ ...q, sort: `${def.metric_id}:${next}`, offset: 0 })} scroll={false} title={`Sort by ${def.label}. Companies without a value come last.`}
        className={cn("ui no-underline hover:text-fg", active ? "font-semibold text-fg" : "text-fg-muted")}>
        {def.label}{arrow(active, dir === "desc")}
      </Link>
    </th>
  );
}

function Evidence({ row }: { row: ScreenerRow }) {
  if (row.state !== "AVAILABLE" || !row.coverage || !row.period || !row.freshness) return null;
  const cls = classificationText(row.coverage.evidence_classification);
  const source = row.coverage.evidence_classification === "REAL_SOURCE_DECLARED" ? "SEC filings" : row.coverage.evidence_classification === "MIXED_SOURCES" ? "Mixed sources" : "Test or unverified";
  return (
    <>
      <td className="whitespace-nowrap" title={`Year ended ${row.period.period_end}, ${row.freshness.period_age_days} days before the as-of time. Latest filing available ${row.freshness.latest_research_available_at ?? "not recorded"}.`}>
        FY{row.period.fiscal_year}{row.period.restated ? <span className="badge badge-warning ml-1.5">Restated</span> : null}
      </td>
      <td className="whitespace-nowrap" title={`${row.available_metric_count} of ${row.metric_count} figures available, from ${row.coverage.filing_count} filings and ${row.coverage.fact_count} facts. ${cls.label}.`}>
        <span className={cls.tone === "ok" ? "badge badge-success" : "badge badge-warning"}>{source}</span>
      </td>
    </>
  );
}

export function ScreenerTable({ q, view, watched, saved }: { q: ScreenerQuery; view: ScreenerView; watched: Set<string>; saved: boolean }) {
  const cols = visibleMetrics(q, view.metrics);
  const bySymbol = q.sort.startsWith("symbol");
  return (
    <DataTable caption="Screener results" captionHidden testId="screener-table" className="mb-0 rounded-none border-0">
      <thead>
        <tr>
          <th scope="col" aria-sort={bySymbol ? (q.sort.endsWith("desc") ? "descending" : "ascending") : "none"}>
            <Link href={screenerHref({ ...q, sort: q.sort === "symbol:asc" ? "symbol:desc" : "symbol:asc", offset: 0 })} scroll={false} className="ui text-fg-muted no-underline hover:text-fg">Company{arrow(bySymbol, q.sort.endsWith("desc"))}</Link>
          </th>
          {cols.map((def) => <SortHead key={def.metric_id} q={q} def={def} />)}
          <th scope="col">Year</th><th scope="col">Source</th><th scope="col"><span className="sr-only">Compare</span></th>
        </tr>
      </thead>
      <tbody>
        {view.rows.map((row) => {
          const inCompare = q.compare.includes(row.instrument_id);
          const full = !inCompare && q.compare.length >= MAX_COMPARE;
          const symbol = row.symbol ?? row.instrument_id;
          return (
            <tr key={row.instrument_id} data-testid={`row-${row.symbol}`} className={inCompare ? "row-selected" : undefined}>
              <th scope="row">
                <span className="flex items-center gap-2">
                  <WatchButton instrumentId={row.instrument_id} symbol={symbol} watched={watched.has(row.instrument_id)} saved={saved} />
                  <Link href={fundamentalsUrl(row.instrument_id, q.asOfDay)} className="table-link" data-testid={`open-${row.symbol}`} aria-label={`Open fundamentals for ${symbol}`}><strong>{symbol}</strong></Link>
                  {row.asset_class === "ETF" ? <span className="text-xs text-fg-muted">ETF</span> : null}
                  {row.synthetic_demo ? <OriginBadge classification={null} syntheticFlag /> : null}
                </span>
              </th>
              {row.state === "AVAILABLE" ? (
                <>
                  {cols.map((def) => <MetricCell key={def.metric_id} def={def} cell={row.metrics[def.metric_id]} />)}
                  <Evidence row={row} />
                  <td className="cell-action">{full
                    ? <span className="text-xs text-fg-muted" title={`At most ${MAX_COMPARE} companies`}>List is full</span>
                    : <Link href={screenerHref({ ...q, compare: toggleCompare(q.compare, row.instrument_id) })} scroll={false} className="table-link" data-testid={`compare-${row.symbol}`}>{inCompare ? "Remove" : "Compare"}</Link>}</td>
                </>
              ) : <td colSpan={cols.length + 3} className="text-sm text-fg-muted" title={row.reason ?? undefined}>No metrics. {rowReasonText(row)}</td>}
            </tr>
          );
        })}
      </tbody>
    </DataTable>
  );
}

export function ComparePanel({ q, view }: { q: ScreenerQuery; view: ScreenerView }) {
  const rows = q.compare.map((id) => view.rows.find((r) => r.instrument_id === id)).filter((r): r is ScreenerRow => Boolean(r));
  const groups = [...new Set(view.metrics.map((m) => m.group))];
  const na = (text = "Not available") => <span className="text-fg-muted">{text}</span>;
  return (
    <Panel title="Side by side" description="The latest annual figures of each company. Nothing is ranked or scored." data-testid="compare-panel" id="compare" className="mt-5 scroll-mt-16" bodyClassName="p-0"
      actions={<Link href={screenerHref({ ...q, compare: [] })} scroll={false} className={buttonClass({ size: "xs" })}>Clear</Link>}>
      <DataTable caption="Company comparison" captionHidden testId="compare-table" className="mb-0 rounded-none border-0">
        <thead>
          <tr>
            <th scope="col">Figure</th>
            {rows.map((r) => (
              <th scope="col" key={r.instrument_id} className="!text-right">
                <span className="flex items-center justify-end gap-1.5">
                  {r.synthetic_demo ? <OriginBadge classification={null} syntheticFlag /> : null}
                  <Link href={fundamentalsUrl(r.instrument_id, q.asOfDay)} className="table-link">{r.symbol}</Link>
                  <Link href={screenerHref({ ...q, compare: q.compare.filter((x) => x !== r.instrument_id) })} scroll={false} aria-label={`Remove ${r.symbol} from comparison`}
                    className="ui grid size-6 place-items-center rounded-sm text-fg-muted hover:bg-surface hover:text-fg"><X aria-hidden="true" className="size-3.5" /></Link>
                </span>
                <span className="block text-xs font-normal" title={r.period?.period_end}>{r.period ? `FY${r.period.fiscal_year}` : "No annual figures"}</span>
              </th>
            ))}
          </tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g}>
            <tr><th scope="rowgroup" colSpan={rows.length + 1} className="!bg-surface-inset text-xs font-semibold !text-fg-muted">{view.metrics.find((m) => m.group === g)?.group_label}</th></tr>
            {view.metrics.filter((m) => m.group === g).map((def) => (
              <tr key={def.metric_id} data-testid={`cmp-${def.metric_id}`}>
                <th scope="row" className="font-normal">{TERM[def.metric_id] ? <Term id={TERM[def.metric_id]} align="start">{def.label}</Term> : def.label}</th>
                {rows.map((r) => <MetricCell key={r.instrument_id} def={def} cell={r.state === "AVAILABLE" ? r.metrics[def.metric_id] : undefined} />)}
              </tr>
            ))}
          </tbody>
        ))}
        <tbody>
          <tr><th scope="rowgroup" colSpan={rows.length + 1} className="!bg-surface-inset text-xs font-semibold !text-fg-muted">Where the figures come from</th></tr>
          <tr><th scope="row" className="font-normal">Figures available</th>{rows.map((r) => <td key={r.instrument_id} className="num text-right">{r.state === "AVAILABLE" ? `${r.available_metric_count} of ${r.metric_count}` : na("None")}</td>)}</tr>
          <tr><th scope="row" className="font-normal">Source</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.coverage ? classificationText(r.coverage.evidence_classification).label : na()}</td>)}</tr>
          <tr data-testid="cmp-price"><th scope="row" className="font-normal">Price used for valuation</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.market?.state === "AVAILABLE"
            ? <span title={`${r.market.source ? Object.values(r.market.source).join(" / ") : ""} ${r.market.content_sha256 ?? ""}`}>{r.market.bar_open_at?.slice(0, 10) ?? r.market.observed_at?.slice(0, 10)} close, {r.market.currency}</span>
            : <span className="text-fg-muted" title={r.market?.reason ?? ""}>Unavailable</span>}</td>)}</tr>
          <tr><th scope="row" className="font-normal">Provider</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.coverage?.providers.join(", ") || na()}</td>)}</tr>
          <tr><th scope="row" className="font-normal">Latest filing available</th>{rows.map((r) => <td key={r.instrument_id} className="num text-right">{r.freshness?.latest_research_available_at?.slice(0, 10) ?? na()}</td>)}</tr>
          <tr><th scope="row" className="font-normal">Days since year end</th>{rows.map((r) => <td key={r.instrument_id} className="num text-right">{r.freshness ? r.freshness.period_age_days : na()}</td>)}</tr>
          <tr><th scope="row" className="font-normal">Ratio set hash</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.period ? <code title={r.period.set_hash}>{r.period.set_hash.slice(0, 10)}</code> : na()}</td>)}</tr>
        </tbody>
      </DataTable>
      <div className="px-4 pb-3"><SubstituteNotes codes={rows.flatMap((r) => Object.values(r.metrics).flatMap((m) => m.substitutes ?? []))} /></div>
    </Panel>
  );
}

export function ScreenerSummary({ q, view }: { q: ScreenerQuery; view: ScreenerView }) {
  const compared = q.compare.length;
  if (q.view === "watchlist" && compared === 0 && view.not_comparable.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5 text-sm text-fg-muted" data-testid="screener-summary">
      {q.view === "watchlist" ? null : <span title={`${view.universe_size} in universe, as of ${view.as_of}`}>
        <strong className="num font-semibold text-fg">{view.matched} {view.matched === 1 ? "match" : "matches"}</strong> of {view.universe_size}, {view.with_fundamentals} with company filings
      </span>}
      <Conditions q={q} view={view} />
      {compared > 0 ? <a href="#compare" className="text-accent-fg">Comparing {compared} {compared === 1 ? "company" : "companies"}</a> : null}
      {view.not_comparable.length ? (
        <span role="status" className="text-warning-fg" data-testid="not-comparable">
          Not compared, because the currencies differ or are not stated: {view.not_comparable.map((id) => view.metrics.find((m) => m.metric_id === id)?.label ?? id).join(", ")}
        </span>
      ) : null}
    </div>
  );
}

export function ScreenerLimitations({ q, view, saved }: { q: ScreenerQuery; view: ScreenerView; saved: boolean }) {
  return (<>
    <SubstituteNotes codes={view.rows.flatMap((r) => visibleMetrics(q, view.metrics).flatMap((m) => r.metrics[m.metric_id]?.substitutes ?? []))} />
    <TechnicalDetails summary="How this list is made" className="mt-4">
      <ul className="m-0 list-disc pl-4">
        {view.limitations.map((l) => <li key={l} title={l}>{codeWords(l)}</li>)}
        <li>{saved ? "The watch list is saved in the platform." : "The saved watch list cannot be read. Stars are kept in this browser only."}</li>
      </ul>
      <p className="mb-0 mt-2 text-xs">Schema {view.schema_version}, content hash <code>{view.content_hash}</code></p>
    </TechnicalDetails>
  </>  );
}
