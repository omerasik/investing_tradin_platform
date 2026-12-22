import React from "react";
import Link from "next/link";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { formatCompactAmount, formatMultiple, formatPercent } from "../../lib/format-decimal";
import { classificationText, fundamentalsHref, reasonText } from "../../lib/fundamentals-workspace";
import {
  FILTER_OPERATORS, MAX_COMPARE, OPERATOR_SYMBOL, rowReasonText, screenerHref, toggleCompare,
  type ScreenerCell, type ScreenerMetricDef, type ScreenerQuery, type ScreenerRow, type ScreenerView,
} from "../../lib/research-screener";
import { WatchButton } from "./watch-button";

// The workspace opens at the same as-of day as the screen, so both show the same point-in-time evidence.
const fundamentalsUrl = (id: string, asOfDay: string | null) => fundamentalsHref(id, { basis: "annual", asOfDay });
const TABLE_GROUPS = ["growth", "profitability", "valuation", "balance_sheet", "cash_flow"];

function show(def: ScreenerMetricDef, cell: ScreenerCell): string | null {
  if (def.display === "percent") return formatPercent(cell.value);
  if (def.display === "currency" || def.display === "currency_per_share") return formatCompactAmount(cell.value);
  return formatMultiple(cell.value);
}

export function MetricCell({ def, cell }: { def: ScreenerMetricDef; cell: ScreenerCell | undefined }) {
  if (!cell || cell.state !== "AVAILABLE") {
    const code = cell?.reasons[0] ?? "INPUT_MISSING";
    return <td className="num text-right"><span className="fw-na" title={`${reasonText(code)} (${code})`}>Unavailable</span></td>;
  }
  const text = show(def, cell);
  if (text === null) return <td className="num text-right"><span className="fw-na" title="Value is not finite">Unavailable</span></td>;
  const unit = def.display === "currency" || def.display === "currency_per_share" ? ` ${cell.currency ?? ""}` : "";
  return <td className="num text-right" data-exact={cell.value ?? undefined} title={`Exact: ${cell.value}`}>{text}{unit}</td>;
}

function Chips({ q, view }: { q: ScreenerQuery; view: ScreenerView }) {
  if (q.filters.length === 0) return null;
  const label = new Map(view.metrics.map((m) => [m.metric_id, m.label]));
  return (
    <ul className="sc-chips" aria-label="Active filters" data-testid="active-filters">
      {q.filters.map((f) => {
        const [metric, op, value] = f.split(":");
        const rest = q.filters.filter((x) => x !== f);
        return (
          <li key={f} className="fw-chip">
            {label.get(metric) ?? metric} {OPERATOR_SYMBOL[op]} {value}
            {view.excluded_unavailable[f] ? <span className="fw-sub"> · {view.excluded_unavailable[f]} unevaluable</span> : null}
            <Link href={screenerHref({ ...q, filters: rest, offset: 0 })} aria-label={`Remove filter ${label.get(metric) ?? metric}`}> ×</Link>
          </li>
        );
      })}
    </ul>
  );
}

export function ScreenerControls({ q, metrics }: { q: ScreenerQuery; metrics: ScreenerMetricDef[] }) {
  return (
    <form method="get" action="/instruments/screener" className="fw-controls sc-form" data-testid="screener-form" aria-label="Screener filters">
      <label>Search<input name="query" defaultValue={q.query} placeholder="Symbol or ID" maxLength={160} className="sc-input" /></label>
      <label>Asset class
        <select name="asset_class" defaultValue={q.assetClass} className="sc-input">
          <option value="">Equity and ETF</option><option value="EQUITY">Equity</option><option value="ETF">ETF</option>
        </select>
      </label>
      <label>As of (UTC day)<input type="date" name="as_of_day" defaultValue={q.asOfDay ?? ""} className="sc-input" /></label>
      <label>Add filter
        <span className="sc-filter-row">
          <select name="nf_metric" defaultValue="" className="sc-input" aria-label="Filter metric">
            <option value="">Metric…</option>
            {metrics.map((m) => <option key={m.metric_id} value={m.metric_id}>{m.label}</option>)}
          </select>
          <select name="nf_op" defaultValue="gte" className="sc-input" aria-label="Filter operator">
            {FILTER_OPERATORS.map((op) => <option key={op} value={op}>{OPERATOR_SYMBOL[op]}</option>)}
          </select>
          <input name="nf_value" inputMode="decimal" placeholder="0.15" className="sc-input sc-num" aria-label="Filter value (decimal; 0.15 = 15%)" />
        </span>
      </label>
      {q.filters.map((f) => <input key={f} type="hidden" name="filter" value={f} />)}
      {q.sort !== "symbol:asc" ? <input type="hidden" name="sort" value={q.sort} /> : null}
      {q.compare.length ? <input type="hidden" name="compare" value={q.compare.join(",")} /> : null}
      {q.view === "watchlist" ? <input type="hidden" name="view" value="watchlist" /> : null}
      <button type="submit" className="sc-btn" data-testid="screener-apply">Apply</button>
      <Link href="/instruments/screener" className="table-link">Reset</Link>
    </form>
  );
}

function SortHead({ q, def }: { q: ScreenerQuery; def: ScreenerMetricDef }) {
  const [key, dir] = q.sort.split(":");
  const active = key === def.metric_id;
  const next = active && dir === "desc" ? "asc" : "desc";
  return (
    <th scope="col" className="text-right" aria-sort={active ? (dir === "desc" ? "descending" : "ascending") : "none"}>
      <Link href={screenerHref({ ...q, sort: `${def.metric_id}:${next}`, offset: 0 })} title={`Sort by ${def.label}; unavailable values always last`}>
        {def.label}{active ? (dir === "desc" ? " ↓" : " ↑") : ""}
      </Link>
    </th>
  );
}

function RowIdentity({ row, asOfDay }: { row: ScreenerRow; asOfDay: string | null }) {
  return (
    <>
      <Link href={fundamentalsUrl(row.instrument_id, asOfDay)} className="table-link" data-testid={`open-${row.symbol}`} aria-label={`Open fundamentals for ${row.symbol}`}><strong>{row.symbol ?? row.instrument_id}</strong></Link>
      <div className="fw-sub">{row.asset_class}{row.synthetic_demo ? " · DEMO" : ""}</div>
    </>
  );
}

function Coverage({ row }: { row: ScreenerRow }) {
  if (row.state !== "AVAILABLE" || !row.coverage || !row.period || !row.freshness) {
    return <td colSpan={3}><span className="fw-na" title={row.reason ?? ""}>{rowReasonText(row)}</span></td>;
  }
  const cls = classificationText(row.coverage.evidence_classification);
  return (
    <>
      <td title={`Period end ${row.period.period_end}; latest research-available ${row.freshness.latest_research_available_at ?? "n/a"}`}>
        FY{row.period.fiscal_year}{row.period.restated ? <span className="fw-restated"> Restated</span> : null}
        <div className="fw-sub">{row.freshness.period_age_days} d old at as-of</div>
      </td>
      <td className="num">{row.available_metric_count}/{row.metric_count}<div className="fw-sub">{row.coverage.filing_count} filings · {row.coverage.fact_count} facts</div></td>
      <td><span className="fw-chip" data-tone={cls.tone} title={cls.label}>{row.coverage.evidence_classification === "REAL_SOURCE_DECLARED" ? "SEC declared" : row.coverage.evidence_classification === "MIXED_SOURCES" ? "Mixed" : "Fixture / unverified"}</span></td>
    </>
  );
}

export function ScreenerTable({ q, view, watched, saved }: { q: ScreenerQuery; view: ScreenerView; watched: Set<string>; saved: boolean }) {
  const cols = view.metrics.filter((m) => TABLE_GROUPS.includes(m.group));
  const groups = TABLE_GROUPS.map((g) => ({ g, items: cols.filter((c) => c.group === g) })).filter((x) => x.items.length);
  return (
    <div className="fw-scroll" tabIndex={0} role="region" aria-label="Screener results">
      <table className="data-table fw-table sc-table" data-testid="screener-table">
        <caption className="sr-only">Equity and ETF screener. Latest annual-period metrics; unavailable values are never zero.</caption>
        <thead>
          <tr>
            <th scope="col" rowSpan={2}><Link href={screenerHref({ ...q, sort: q.sort === "symbol:asc" ? "symbol:desc" : "symbol:asc", offset: 0 })}>Instrument{q.sort.startsWith("symbol") ? (q.sort.endsWith("desc") ? " ↓" : " ↑") : ""}</Link></th>
            <th scope="col" rowSpan={2}>Watch</th><th scope="col" rowSpan={2}>Compare</th>
            <th scope="col" rowSpan={2}>Period</th><th scope="col" rowSpan={2} className="text-right">Coverage</th><th scope="col" rowSpan={2}>Source</th>
            {groups.map(({ g, items }) => <th scope="colgroup" colSpan={items.length} key={g} className="sc-group">{items[0].group_label}</th>)}
          </tr>
          <tr>{groups.flatMap(({ items }) => items.map((def) => <SortHead key={def.metric_id} q={q} def={def} />))}</tr>
        </thead>
        <tbody>
          {view.rows.map((row) => {
            const inCompare = q.compare.includes(row.instrument_id);
            const toggled = toggleCompare(q.compare, row.instrument_id);
            const full = !inCompare && q.compare.length >= MAX_COMPARE;
            return (
              <tr key={row.instrument_id} data-testid={`row-${row.symbol}`}>
                <th scope="row"><RowIdentity row={row} asOfDay={q.asOfDay} /></th>
                <td className="text-center"><WatchButton instrumentId={row.instrument_id} symbol={row.symbol ?? row.instrument_id} watched={watched.has(row.instrument_id)} saved={saved} /></td>
                <td>{row.state === "AVAILABLE"
                  ? (full ? <span className="fw-na" title={`At most ${MAX_COMPARE} instruments`}>Full</span>
                    : <Link href={screenerHref({ ...q, compare: toggled })} className="table-link" data-testid={`compare-${row.symbol}`}>{inCompare ? "Remove" : "Compare"}</Link>)
                  : <span className="fw-na">n/a</span>}</td>
                <Coverage row={row} />
                {row.state === "AVAILABLE"
                  ? cols.map((def) => <MetricCell key={def.metric_id} def={def} cell={row.metrics[def.metric_id]} />)
                  : <td colSpan={cols.length}><span className="fw-na">No metrics: {reasonText(row.reason)}</span></td>}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ComparePanel({ q, view }: { q: ScreenerQuery; view: ScreenerView }) {
  const rows = q.compare.map((id) => view.rows.find((r) => r.instrument_id === id)).filter((r): r is ScreenerRow => Boolean(r));
  const groups = [...new Set(view.metrics.map((m) => m.group))];
  return (
    <Panel title={`Comparison (${rows.length})`} description="Same annual-period ratios, side by side. No ranking or score." data-testid="compare-panel"
      actions={<Link href={screenerHref({ ...q, compare: [] })} className="table-link">Clear</Link>}>
      <div className="fw-scroll" tabIndex={0} role="region" aria-label="Company comparison">
        <table className="data-table fw-table" data-testid="compare-table">
          <caption className="sr-only">Company comparison of fundamentals metrics for the latest annual period of each instrument.</caption>
          <thead>
            <tr>
              <th scope="col">Metric</th>
              {rows.map((r) => (
                <th scope="col" key={r.instrument_id} className="text-right">
                  <Link href={fundamentalsUrl(r.instrument_id, q.asOfDay)} className="table-link">{r.symbol}</Link>{r.synthetic_demo ? <span className="fw-sub"> DEMO</span> : null}
                  <div className="fw-sub">{r.period ? `FY${r.period.fiscal_year} · ${r.period.period_end}` : r.state.replace(/_/g, " ").toLowerCase()}</div>
                  <Link href={screenerHref({ ...q, compare: q.compare.filter((x) => x !== r.instrument_id) })} className="fw-sub" aria-label={`Remove ${r.symbol} from comparison`}>remove</Link>
                </th>
              ))}
            </tr>
          </thead>
          {groups.map((g) => (
            <tbody key={g}>
              <tr><th scope="rowgroup" colSpan={rows.length + 1} className="sc-group">{view.metrics.find((m) => m.group === g)?.group_label}</th></tr>
              {view.metrics.filter((m) => m.group === g).map((def) => (
                <tr key={def.metric_id} data-testid={`cmp-${def.metric_id}`}>
                  <th scope="row">{def.label}</th>
                  {rows.map((r) => <MetricCell key={r.instrument_id} def={def} cell={r.state === "AVAILABLE" ? r.metrics[def.metric_id] : undefined} />)}
                </tr>
              ))}
            </tbody>
          ))}
          <tbody>
            <tr><th scope="rowgroup" colSpan={rows.length + 1} className="sc-group">Evidence</th></tr>
            <tr><th scope="row">Data coverage</th>{rows.map((r) => <td key={r.instrument_id} className="num text-right">{r.state === "AVAILABLE" ? `${r.available_metric_count}/${r.metric_count} metrics` : "none"}</td>)}</tr>
            <tr><th scope="row">Declared source</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.coverage ? classificationText(r.coverage.evidence_classification).label : "n/a"}</td>)}</tr>
            <tr data-testid="cmp-price"><th scope="row">Valuation price</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.market?.state === "AVAILABLE"
              ? <span title={`${r.market.source ? Object.values(r.market.source).join(" / ") : ""} · ${r.market.content_sha256 ?? ""}`}>{r.market.bar_open_at?.slice(0, 10) ?? r.market.observed_at?.slice(0, 10)} close · {r.market.currency}</span>
              : <span className="fw-na" title={r.market?.reason ?? ""}>Unavailable</span>}</td>)}</tr>
            <tr><th scope="row">Providers</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.coverage?.providers.join(", ") || "n/a"}</td>)}</tr>
            <tr><th scope="row">Latest filing available</th>{rows.map((r) => <td key={r.instrument_id} className="text-right">{r.freshness?.latest_research_available_at?.slice(0, 10) ?? "n/a"}</td>)}</tr>
            <tr><th scope="row">Period age at as-of</th>{rows.map((r) => <td key={r.instrument_id} className="num text-right">{r.freshness ? `${r.freshness.period_age_days} d` : "n/a"}</td>)}</tr>
            <tr><th scope="row">Ratio set hash</th>{rows.map((r) => <td key={r.instrument_id} className="text-right"><code title={r.period?.set_hash}>{r.period?.set_hash.slice(0, 10) ?? "n/a"}</code></td>)}</tr>
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

export function ScreenerSummary({ q, view }: { q: ScreenerQuery; view: ScreenerView }) {
  return (
    <div className="sc-summary" data-testid="screener-summary">
      <span><strong className="num">{view.universe_size}</strong> in universe</span>
      <span><strong className="num">{view.with_fundamentals}</strong> with admitted fundamentals</span>
      <span><strong className="num">{view.matched}</strong> match{view.matched === 1 ? "" : "es"}</span>
      <span className="fw-sub">as of {view.as_of.slice(0, 10)} UTC · sort {view.sort}</span>
      <Chips q={q} view={view} />
      {view.not_comparable.length ? (
        <span role="status" className="fw-restated" data-testid="not-comparable">
          Not compared (mixed or unstated currency): {view.not_comparable.map((id) => view.metrics.find((m) => m.metric_id === id)?.label ?? id).join(", ")}
        </span>
      ) : null}
    </div>
  );
}

export function ScreenerLimitations({ view, saved }: { view: ScreenerView; saved: boolean }) {
  return (
    <TechnicalDetails summary="Method, provenance and limitations" className="mt-2">
      <ul className="m-0 list-disc pl-4 text-xs">
        {view.limitations.map((l) => <li key={l}>{l.toLowerCase().replace(/_/g, " ")}</li>)}
        <li>{saved ? "The watch list is saved in the platform." : "The saved watch list cannot be read. Stars are kept only in a cookie of this browser."} It is a personal bookmark and grants no authority.</li>
      </ul>
      <p className="text-xs">Schema {view.schema_version} · content hash <code>{view.content_hash}</code></p>
    </TechnicalDetails>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return <StateNotice tone="blocked" title={title}>{children}</StateNotice>;
}
