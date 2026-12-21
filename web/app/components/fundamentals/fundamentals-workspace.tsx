import React from "react";
import Link from "next/link";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { KeyValueGrid } from "../key-value-grid";
import { Timestamp } from "../trade-explorer/timestamp";
import { formatCompactAmount, formatMultiple, formatPercent, formatRatio } from "../../lib/format-decimal";
import { plotNumber } from "../../lib/performance-analytics";
import {
  GROUP_LABELS, LINE_ITEM_LABELS, RATIO_LABELS, STATEMENT_LABELS, STATEMENT_ORDER,
  classificationText, distinctReasons, fundamentalsHref, lineItemsOf, periodLabel, periodsOf, reasonText, seriesOf,
  type Basis, type FundFiling, type FundLineItem, type FundMarket, type FundPeriod, type FundRatio, type FundamentalsView,
} from "../../lib/fundamentals-workspace";

const NA = (reason: string | null | undefined) => (
  <span className="fw-na" title={`${reasonText(reason)} (${reason ?? "UNAVAILABLE"})`}>Unavailable</span>
);

function ratioText(ratio: FundRatio): string | null {
  switch (ratio.display) {
    case "percent": return formatPercent(ratio.value);
    case "currency": case "currency_per_share": return formatCompactAmount(ratio.value);
    default: return formatMultiple(ratio.value);
  }
}

function RatioCell({ ratio }: { ratio: FundRatio | undefined }) {
  if (!ratio) return <td className="num text-right">{NA("INPUT_MISSING")}</td>;
  if (ratio.state !== "AVAILABLE") return <td className="num text-right">{NA(ratio.reasons[0])}</td>;
  const shown = ratioText(ratio);
  if (shown === null) return <td className="num text-right">{NA("VALUE_NOT_FINITE")}</td>;
  const unit = ratio.display === "currency" || ratio.display === "currency_per_share" ? ` ${ratio.currency ?? ""}` : "";
  return <td className="num text-right" data-exact={ratio.value ?? undefined} title={`Exact: ${ratio.value}`}>{shown}{unit}</td>;
}

function LineCell({ item }: { item: FundLineItem | undefined }) {
  if (!item || item.state !== "AVAILABLE") return <td className="num text-right">{NA(item?.reason ?? "INPUT_MISSING")}</td>;
  const shares = item.unit === "shares";
  const shown = formatCompactAmount(item.value);
  const per = item.unit?.endsWith("/shares");
  const text = shown === null ? null : shares ? shown : per ? formatRatio(item.value) : shown;
  if (text === null) return <td className="num text-right">{NA("VALUE_NOT_FINITE")}</td>;
  const unit = shares ? " sh" : ` ${item.currency ?? ""}`;
  const amended = (item.revision ?? 0) > 0 || (item.form_type ?? "").endsWith("/A");
  return (
    <td className="num text-right" data-exact={item.value} title={`Exact: ${item.value} · ${item.concept} · ${item.form_type} ${item.filing_id} r${item.revision}`}>
      {text}{unit}{amended ? <span className="fw-amended" title="From an amended or revised filing"> ◆</span> : null}
    </td>
  );
}

function PeriodHeads({ periods }: { periods: FundPeriod[] }) {
  return (
    <>
      {periods.map((period) => (
        <th scope="col" key={period.period_end} className="text-right">
          <div>{periodLabel(period)}</div>
          <div className="fw-sub">{period.period_end}{period.currencies.length ? ` · ${period.currencies.join("/")}` : ""}</div>
          {period.restated ? <div className="fw-restated" title="A later filing revised this period; the latest revision visible at the as-of date is shown">Restated</div> : null}
        </th>
      ))}
    </>
  );
}

function Matrix({ caption, periods, children, testId }: { caption: string; periods: FundPeriod[]; children: React.ReactNode; testId: string }) {
  return (
    <div className="fw-scroll" tabIndex={0} role="region" aria-label={caption}>
      <table className="data-table fw-table" data-testid={testId}>
        <caption className="sr-only">{caption}</caption>
        <thead><tr><th scope="col">Metric</th><PeriodHeads periods={periods} /></tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

function WhyUnavailable({ reasons }: { reasons: Map<string, number> }) {
  if (reasons.size === 0) return null;
  return (
    <TechnicalDetails summary={`Why some cells are unavailable (${reasons.size})`} className="mt-2">
      <ul className="m-0 list-disc pl-4 text-xs" data-testid="why-unavailable">
        {[...reasons.entries()].sort().map(([code, count]) => <li key={code}><strong>{reasonText(code)}</strong> <code>{code}</code> × {count}</li>)}
      </ul>
    </TechnicalDetails>
  );
}

function Sparkline({ values }: { values: (string | null | undefined)[] }) {
  const points = values.map((v) => plotNumber(v));
  const valid = points.filter((v): v is number => v !== null);
  if (valid.length < 2) return <span className="fw-na" title="Fewer than two verified values">—</span>;
  const lo = Math.min(...valid), hi = Math.max(...valid), span = hi - lo || 1;
  // Oldest on the left: periods arrive newest first.
  const ordered = [...points].reverse();
  const step = 80 / Math.max(1, ordered.length - 1);
  const path = ordered.map((v, i) => (v === null ? null : `${(i * step).toFixed(1)},${(18 - ((v - lo) / span) * 16).toFixed(1)}`)).filter(Boolean);
  return (
    <svg viewBox="0 0 80 20" width="80" height="20" role="img" aria-label={`Trend over ${valid.length} periods, oldest to newest`} className="fw-spark">
      <polyline points={path.join(" ")} fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

const COMPARISON = ["revenue_growth_yoy", "gross_margin", "operating_margin", "net_margin", "roe_annual_ending_equity", "current_ratio", "free_cash_flow"];

function Provenance({ filings, truncated }: { filings: FundFiling[]; truncated: boolean }) {
  return (
    <div className="fw-scroll" tabIndex={0} role="region" aria-label="Filing provenance">
      <table className="data-table fw-table" data-testid="provenance-table">
        <caption className="sr-only">Admitted filings with periods, clocks, source and payload hash</caption>
        <thead><tr>
          <th scope="col">Filing</th><th scope="col">Form / rev</th><th scope="col">Reporting period</th><th scope="col">Fiscal</th>
          <th scope="col">Accepted (UTC)</th><th scope="col">Research-available (UTC)</th><th scope="col">Ingested (UTC)</th>
          <th scope="col">Source</th><th scope="col">Payload SHA-256</th>
        </tr></thead>
        <tbody>
          {filings.map((f) => (
            <tr key={`${f.filing_id}-${f.revision}`} data-testid="filing-row">
              <th scope="row"><code>{f.filing_id}</code></th>
              <td>{f.form_type} · r{f.revision}</td>
              <td className="num">{f.period_start} → {f.period_end}</td>
              <td>{f.fiscal_period} {f.fiscal_year}</td>
              <td><Timestamp value={f.accepted_at} /></td>
              <td><Timestamp value={f.research_available_at} /></td>
              <td><Timestamp value={f.ingested_at} /></td>
              <td>
                <span className="fw-chip" data-class={f.source_class}>{f.source_class === "SEC_EDGAR_DECLARED" ? "SEC (declared)" : "Not a declared real source"}</span>
                <div className="fw-sub">{f.provider} / {f.terms_version}</div>
                <div className="fw-sub" title={f.provenance_uri}><code>{f.provenance_uri}</code></div>
              </td>
              <td><code title={f.raw_payload_sha256}>{f.raw_payload_sha256.slice(0, 12)}…</code></td>
            </tr>
          ))}
        </tbody>
      </table>
      {truncated ? <p className="empty-notice">Only the newest filings are listed; the history is longer.</p> : null}
    </div>
  );
}

export function FundamentalsWorkspace({ view, basis, asOfDay }: { view: FundamentalsView; basis: Basis; asOfDay: string | null }) {
  const periods = periodsOf(view, basis);
  const cls = classificationText(view.evidence_classification);
  const coverage = view.coverage as Record<string, unknown>;
  const text = (key: string): string => {
    const value = coverage[key];
    return Array.isArray(value) ? (value.length ? value.join(", ") : "None") : value === undefined || value === null ? "UNAVAILABLE" : String(value);
  };
  const forms = coverage.forms && typeof coverage.forms === "object"
    ? Object.entries(coverage.forms as Record<string, number>).map(([k, n]) => `${k} × ${n}`).join(", ") : "UNAVAILABLE";
  const ratioOf = (id: string) => (period: FundPeriod) => period.ratios.find((r) => r.ratio_id === id);
  const reasonsFor = (ids: string[]) => distinctReasons(periods.flatMap((p) => p.ratios.filter((r) => ids.includes(r.ratio_id))));

  return (
    <div data-testid="fundamentals-workspace">
      <StateNotice tone={cls.tone === "ok" ? "neutral" : cls.tone === "blocked" ? "blocked" : "warning"}
        title={cls.label} className="mb-4" role="note">
        <span data-testid="evidence-classification">{view.evidence_classification}</span>
        {view.synthetic_demo ? " · DEMO instrument" : ""}
        {view.state === "UNAVAILABLE" ? null : ". Values are as reported in the admitted filings, research evidence only (tier T1: no performance claims)."}
      </StateNotice>

      <nav className="fw-nav ui mb-4" aria-label="Fundamentals sections">
        {[["overview", "Overview"], ["statements", "Statements"], ["growth", "Growth & profitability"], ["valuation", "Valuation"],
          ["balance", "Balance sheet"], ["cashflow", "Cash flow"], ["compare", "Comparison"], ["provenance", "Provenance"]].map(([id, label]) => (
          <a key={id} href={`#${id}`}>{label}</a>
        ))}
      </nav>

      <Panel as="section" id="overview" className="mb-4" title="Company overview"
        description="Identity and filing coverage. Sector, business description and market capitalisation are not admitted evidence and are not shown.">
        <KeyValueGrid columns={4} items={[
          { key: "sym", label: "Instrument", value: `${view.symbol ?? "?"} · ${view.asset_class ?? "?"}` },
          { key: "n", label: "Filings / facts", value: `${text("filing_count")} / ${text("fact_count")}` },
          { key: "forms", label: "Forms", value: forms },
          { key: "span", label: "Periods covered", value: `${text("first_period_end")} → ${text("last_period_end")}` },
          { key: "avail", label: "Latest research-available", value: <Timestamp value={coverage.latest_research_available_at as string | undefined} /> },
          { key: "ing", label: "Latest ingested", value: <Timestamp value={coverage.latest_ingested_at as string | undefined} /> },
          { key: "prov", label: "Source / terms", value: text("providers") },
          { key: "asof", label: "As of (both clocks)", value: <Timestamp value={view.as_of} /> },
        ]} />
        <p className="m-0 text-2xs text-fg-subtle">
          Knowledge is gated twice: a filing counts only when research-available and ingested by the as-of time. A restatement replaces
          the original only from its own availability. Calculation {view.calculation_version}, concept map {view.concept_map_version}.
        </p>
      </Panel>

      <form method="get" className="fw-controls ui mb-4" aria-label="Fundamentals view controls">
        <div role="group" aria-label="Period basis" className="fw-toggle">
          {(["annual", "quarterly"] as const).map((b) => (
            <Link key={b} href={fundamentalsHref(view.instrument_id, { basis: b, asOfDay })} prefetch={false}
              aria-current={b === basis ? "true" : undefined} data-testid={`basis-${b}`}>{b === "annual" ? "Annual (10-K)" : "Quarterly (10-Q)"}</Link>
          ))}
        </div>
        {basis === "quarterly" ? <input type="hidden" name="basis" value="quarterly" /> : null}
        <label>As-of date (UTC)
          <input type="date" name="as_of" defaultValue={asOfDay ?? ""} data-testid="as-of-input" />
        </label>
        <button type="submit" className="pa-apply">Apply</button>
        {asOfDay ? <Link href={fundamentalsHref(view.instrument_id, { basis })} prefetch={false}>Use current time</Link> : null}
      </form>

      {periods.length === 0 ? (
        <StateNotice tone="warning" title={`No ${basis} periods in the admitted filings`} className="mb-4">
          {basis === "annual" ? "No 10-K is admitted at this as-of date." : "No 10-Q is admitted at this as-of date."}
        </StateNotice>
      ) : (
        <>
          <Panel as="section" id="statements" className="mb-4" title="Financial statement history"
            description="Line items exactly as the ratio engine resolves them. ◆ marks a value from an amended or revised filing; hover a value for its exact text and filing.">
            {STATEMENT_ORDER.map((statement) => {
              const names = periods[0].line_items.filter((i) => i.statement === statement).map((i) => i.line_item);
              if (names.length === 0) return null;
              return (
                <div key={statement} className="mb-3">
                  <h3 className="fw-h3">{STATEMENT_LABELS[statement]}</h3>
                  <Matrix caption={`${STATEMENT_LABELS[statement]} by period`} periods={periods} testId={`statement-${statement}`}>
                    {names.map((name) => (
                      <tr key={name} data-line-item={name}>
                        <th scope="row">{LINE_ITEM_LABELS[name] ?? name}</th>
                        {seriesOf(periods, (p) => lineItemsOf(p, statement).find((i) => i.line_item === name)).map((cell) => (
                          <LineCell key={cell.period.period_end} item={cell.item} />
                        ))}
                      </tr>
                    ))}
                  </Matrix>
                </div>
              );
            })}
            <WhyUnavailable reasons={distinctReasons(periods.flatMap((p) => p.line_items))} />
          </Panel>

          <Panel as="section" id="growth" className="mb-4" title="Revenue and earnings growth, profitability and margins">
            {(["growth", "profitability", "per_share"] as const).map((group) => (
              <div key={group} className="mb-3">
                <h3 className="fw-h3">{GROUP_LABELS[group]}</h3>
                <RatioMatrix view={view} periods={periods} group={group} ratioOf={ratioOf} />
              </div>
            ))}
            <WhyUnavailable reasons={reasonsFor([...view.ratio_groups.growth, ...view.ratio_groups.profitability, ...view.ratio_groups.per_share])} />
          </Panel>

          <Panel as="section" id="valuation" className="mb-4" title="Valuation ratios"
            description="Annual fiscal-year basis, never TTM. Each needs an admitted point-in-time price bound to its payload.">
            <StateNotice tone={view.market.state === "AVAILABLE" ? "neutral" : "blocked"} title={`Market evidence: ${view.market.state}`} className="mb-3" role="note">
              {view.market.state === "AVAILABLE"
                ? "Verified raw daily close; valuation assumptions are listed below."
                : <>{view.market.note} <code>{view.market.reason}</code></>}
            </StateNotice>
            {view.market.state === "AVAILABLE" ? <MarketEvidence market={view.market} /> : null}
            <RatioMatrix view={view} periods={periods} group="valuation" ratioOf={ratioOf} />
            <WhyUnavailable reasons={reasonsFor(view.ratio_groups.valuation)} />
          </Panel>

          <Panel as="section" id="balance" className="mb-4" title={GROUP_LABELS.balance_sheet}>
            <RatioMatrix view={view} periods={periods} group="balance_sheet" ratioOf={ratioOf} />
            <WhyUnavailable reasons={reasonsFor(view.ratio_groups.balance_sheet)} />
          </Panel>

          <Panel as="section" id="cashflow" className="mb-4" title={GROUP_LABELS.cash_flow}
            description="Free cash flow = operating cash flow − capital expenditure (engine definition).">
            <RatioMatrix view={view} periods={periods} group="cash_flow" ratioOf={ratioOf} />
            <WhyUnavailable reasons={reasonsFor(view.ratio_groups.cash_flow)} />
          </Panel>

          <Panel as="section" id="compare" className="mb-4" title="Historical comparison"
            description="Key metrics across all admitted periods, oldest to newest in the trend line (placement only; periods with no value are skipped, never drawn as zero).">
            <div className="fw-scroll" tabIndex={0} role="region" aria-label="Historical comparison">
              <table className="data-table fw-table" data-testid="comparison-table">
                <caption className="sr-only">Key metrics by period with trend</caption>
                <thead><tr><th scope="col">Metric</th><PeriodHeads periods={periods} /><th scope="col">Trend</th></tr></thead>
                <tbody>
                  {COMPARISON.map((id) => (
                    <tr key={id} data-ratio={id}>
                      <th scope="row">{RATIO_LABELS[id]}</th>
                      {periods.map((p) => <RatioCell key={p.period_end} ratio={ratioOf(id)(p)} />)}
                      <td><Sparkline values={periods.map((p) => { const r = ratioOf(id)(p); return r?.state === "AVAILABLE" ? r.value : null; })} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}

      <Panel as="section" id="provenance" className="mb-4" title="Source provenance, filing dates, reporting periods and currencies">
        <Provenance filings={view.filings} truncated={view.truncated.filings} />
        {view.truncated.periods ? <p className="empty-notice">Only the most recent periods per basis are presented.</p> : null}
        <TechnicalDetails summary="Definitions, limitations and content hash" className="mt-3">
          <dl className="m-0 text-xs" data-testid="definitions">
            {Object.entries(view.definitions).map(([id, d]) => (
              <div key={id} className="mb-2">
                <dt className="font-semibold">{RATIO_LABELS[id] ?? id} <span className="fw-chip">{d.origin}</span></dt>
                <dd className="m-0 text-fg-muted">{d.formula}{d.notes.length ? ` — ${d.notes.join(", ")}` : ""}</dd>
              </div>
            ))}
          </dl>
          <ul className="m-0 list-disc pl-4 text-xs">{view.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
          <p className="num m-0 mt-2 text-2xs">Content hash {view.content_hash}</p>
        </TechnicalDetails>
      </Panel>
      <Metric label="Evidence" value="Research only" hint="Nothing here is a recommendation, order or executable authority." className="mb-2" />
    </div>
  );
}

function RatioMatrix({ view, periods, group, ratioOf }: {
  view: FundamentalsView; periods: FundPeriod[]; group: string; ratioOf: (id: string) => (p: FundPeriod) => FundRatio | undefined;
}) {
  return (
    <Matrix caption={`${GROUP_LABELS[group]} by period`} periods={periods} testId={`ratios-${group}`}>
      {(view.ratio_groups[group] ?? []).map((id) => (
        <tr key={id} data-ratio={id}>
          <th scope="row" title={view.definitions[id]?.formula}>
            {RATIO_LABELS[id] ?? id}{" "}
            <span className="fw-chip" title={view.definitions[id]?.origin === "PUBLISHED" ? "Passed through as reported" : "Calculated by the platform from reported inputs"}>
              {view.definitions[id]?.origin === "PUBLISHED" ? "reported" : "calc"}
            </span>
          </th>
          {periods.map((p) => <RatioCell key={p.period_end} ratio={ratioOf(id)(p)} />)}
        </tr>
      ))}
    </Matrix>
  );
}

function MarketEvidence({ market }: { market: FundMarket }) {
  const rows: [string, string | undefined][] = [
    ["Price", `${market.price} ${market.currency}`],
    ["Price timestamp (bar close)", market.observed_at],
    ["Bar open", market.bar_open_at],
    ["Ingested", market.ingested_at],
    ["Basis", `${market.price_basis} / ${market.adjustment}`],
    ["Source", market.source ? `${market.source.provider} / ${market.source.dataset} (${market.source.dataset_version})` : undefined],
    ["Terms / authorization", market.source ? `${market.source.terms_version} / ${market.source.authorization_reference}` : undefined],
    ["Payload SHA-256", market.raw_payload_sha256],
    ["Observation SHA-256", market.content_sha256],
    ["Max staleness", `${market.max_staleness_days} days (${market.policy_version})`],
  ];
  return (
    <div className="mb-3" data-testid="market-evidence">
      <dl className="m-0 text-xs">
        {rows.map(([k, v]) => <div key={k} className="mb-1"><dt className="font-semibold">{k}</dt><dd className="num m-0 text-fg-muted">{v}</dd></div>)}
      </dl>
      <h3 className="fw-h3">Valuation assumptions</h3>
      <ul className="m-0 list-disc pl-4 text-xs" data-testid="market-assumptions">{(market.assumptions ?? []).map((a) => <li key={a}>{a}</li>)}</ul>
    </div>
  );
}
