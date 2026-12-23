import React from "react";
import Link from "next/link";
import { SubstituteMark, SubstituteNotes } from "./substitute-note";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { buttonClass } from "../ui/button";
import { Term } from "../ui/tip";
import { DataTable, IdText } from "../data-table";
import { Facts, Missing, When } from "../browse";
import { formatCompactAmount, formatMultiple, formatRatio, percentText } from "../../lib/format-decimal";
import { plotNumber } from "../../lib/performance-analytics";
import {
  GROUP_LABELS, LINE_ITEM_LABELS, RATIO_LABELS, STATEMENT_LABELS, STATEMENT_ORDER,
  classificationText, distinctReasons, fundamentalsHref, lineItemsOf, periodLabel, periodsOf, reasonText, seriesOf,
  type Basis, type FundFiling, type FundLineItem, type FundMarket, type FundPeriod, type FundRatio, type FundamentalsView,
} from "../../lib/fundamentals-workspace";

const NA = (reason: string | null | undefined) => (
  <span className="fw-na text-xs text-fg-muted" title={`${reasonText(reason)} (${reason ?? "UNAVAILABLE"})`}>Unavailable</span>
);
/** Plain-language help for the figures a newcomer meets first. */
const TERM: Record<string, string> = { operating_margin: "operating-margin", free_cash_flow: "free-cash-flow", pe_annual: "pe-ratio" };

function ratioText(ratio: FundRatio): string | null {
  switch (ratio.display) {
    case "percent": return percentText(ratio.ratio_id, ratio.value);
    case "currency": case "currency_per_share": return formatCompactAmount(ratio.value);
    default: return formatMultiple(ratio.value);
  }
}

/** The column head already names a period's currency; a cell repeats it only when it differs or the period mixes several. */
const unitText = (currency: string | null | undefined, period: FundPeriod) =>
  period.currencies.length === 1 && period.currencies[0] === currency ? "" : ` ${currency ?? ""}`;

function RatioCell({ ratio, period }: { ratio: FundRatio | undefined; period: FundPeriod }) {
  if (!ratio) return <td className="num text-right">{NA("INPUT_MISSING")}</td>;
  if (ratio.state !== "AVAILABLE") return <td className="num text-right">{NA(ratio.reasons[0])}</td>;
  const shown = ratioText(ratio);
  if (shown === null) return <td className="num text-right">{NA("VALUE_NOT_FINITE")}</td>;
  const money = ratio.display === "currency" || ratio.display === "currency_per_share";
  return <td className="num whitespace-nowrap text-right" data-exact={ratio.value ?? undefined} title={`Exact: ${ratio.value}${money ? ` ${ratio.currency ?? ""}` : ""}`}>{shown}{money ? unitText(ratio.currency, period) : ""}<SubstituteMark codes={ratio.limitations} /></td>;
}

function LineCell({ item, period }: { item: FundLineItem | undefined; period: FundPeriod }) {
  if (!item || item.state !== "AVAILABLE") return <td className="num text-right">{NA(item?.reason ?? "INPUT_MISSING")}</td>;
  const shares = item.unit === "shares";
  const shown = formatCompactAmount(item.value);
  const per = item.unit?.endsWith("/shares");
  const text = shown === null ? null : shares ? shown : per ? formatRatio(item.value) : shown;
  if (text === null) return <td className="num text-right">{NA("VALUE_NOT_FINITE")}</td>;
  const amended = (item.revision ?? 0) > 0 || (item.form_type ?? "").endsWith("/A");
  return (
    <td className="num whitespace-nowrap text-right" data-exact={item.value} title={`Exact: ${item.value} ${item.unit ?? ""}. ${item.concept}, ${item.form_type} ${item.filing_id}, revision ${item.revision}`}>
      {amended ? <span className="mr-1.5 text-xs font-medium text-warning-fg" title="From an amended or revised filing">amended</span> : null}
      {text}{shares ? " shares" : unitText(item.currency, period)}
    </td>
  );
}

function PeriodHeads({ periods }: { periods: FundPeriod[] }) {
  return (
    <>
      {periods.map((period) => (
        <th scope="col" key={period.period_end} className="w-40 !text-right" title={`Period ended ${period.period_end}`}>
          <span className="block font-semibold text-fg">{periodLabel(period)}</span>
          <span className="block font-normal">{period.currencies.length ? period.currencies.join("/") : "Currency not stated"}</span>
          {period.restated ? <span className="fw-restated badge badge-warning" title="A later filing revised this period. The latest revision known at the as-of date is shown.">Restated</span> : null}
        </th>
      ))}
    </>
  );
}

function Matrix({ caption, periods, children, testId, trend = false }: { caption: string; periods: FundPeriod[]; children: React.ReactNode; testId: string; trend?: boolean }) {
  return (
    <DataTable caption={caption} captionHidden testId={testId} className="mb-0">
      <thead><tr><th scope="col" className="w-64 min-w-36">Figure</th><PeriodHeads periods={periods} />{trend ? <th scope="col" className="w-40">Trend</th> : null}</tr></thead>
      <tbody>{children}</tbody>
    </DataTable>
  );
}

function WhyUnavailable({ reasons }: { reasons: Map<string, number> }) {
  if (reasons.size === 0) return null;
  return (
    <TechnicalDetails summary="Why some figures are unavailable" className="mt-3">
      <ul className="m-0 list-disc pl-4" data-testid="why-unavailable">
        {[...reasons.entries()].sort().map(([code, count]) => <li key={code} title={code}>{reasonText(code)} ({count} {count === 1 ? "figure" : "figures"})</li>)}
      </ul>
    </TechnicalDetails>
  );
}

function Sparkline({ values }: { values: (string | null | undefined)[] }) {
  const points = values.map((v) => plotNumber(v));
  const valid = points.filter((v): v is number => v !== null);
  if (valid.length < 2) return <span className="text-xs text-fg-muted">Too few values</span>;
  const lo = Math.min(...valid), hi = Math.max(...valid), span = hi - lo || 1;
  // Oldest on the left: periods arrive newest first.
  const ordered = [...points].reverse();
  const step = 80 / Math.max(1, ordered.length - 1);
  const path = ordered.map((v, i) => (v === null ? null : `${(i * step).toFixed(1)},${(18 - ((v - lo) / span) * 16).toFixed(1)}`)).filter(Boolean);
  return (
    <svg viewBox="0 0 80 20" width="80" height="20" role="img" aria-label={`Trend over ${valid.length} periods, oldest to newest`} className="block text-accent-fg">
      <polyline points={path.join(" ")} fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

const GLANCE = ["revenue_growth_yoy", "gross_margin", "operating_margin", "net_margin", "roe_annual_ending_equity", "current_ratio", "free_cash_flow"];
const SECTIONS = [["compare", "At a glance"], ["statements", "Statements"], ["growth", "Growth and margins"], ["valuation", "Valuation"],
  ["balance", "Debt and liquidity"], ["cashflow", "Cash flow"], ["provenance", "Filings"]] as const;

function Filings({ filings, truncated }: { filings: FundFiling[]; truncated: boolean }) {
  if (filings.length === 0) return <Missing>No filing is on record.</Missing>;
  return (
    <>
      <DataTable caption="Filing provenance" captionHidden testId="provenance-table" className="mb-0">
        <thead><tr>
          <th scope="col">Filing</th><th scope="col">Period</th><th scope="col">Published</th>
          <th scope="col">Usable from</th><th scope="col">Received here</th><th scope="col">Source</th><th scope="col">SHA-256</th>
        </tr></thead>
        <tbody>
          {filings.map((f) => (
            <tr key={`${f.filing_id}-${f.revision}`} data-testid="filing-row">
              <th scope="row"><span className="block">{f.form_type}, {f.fiscal_period} {f.fiscal_year}</span><code className="whitespace-nowrap text-xs font-normal text-fg-muted">{f.filing_id}, revision {f.revision}</code></th>
              <td className="num whitespace-nowrap">{f.period_start} to {f.period_end}</td>
              <td><When value={f.accepted_at} /></td>
              <td><When value={f.research_available_at} /></td>
              <td><When value={f.ingested_at} /></td>
              <td title={f.provenance_uri}>
                <span className={f.source_class === "SEC_EDGAR_DECLARED" ? "badge badge-success" : "badge badge-warning"}>{f.source_class === "SEC_EDGAR_DECLARED" ? "SEC (declared)" : "Not a declared real source"}</span>
                <span className="mt-0.5 block whitespace-nowrap text-xs text-fg-muted">{f.provider}, {f.terms_version}</span>
              </td>
              <td><IdText value={f.raw_payload_sha256} /></td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      {truncated ? <p className="ui m-0 mt-2 text-sm text-fg-muted">Only the newest filings are listed. More are on record.</p> : null}
    </>
  );
}

const TOGGLE = "ui inline-flex h-8 items-center px-3 text-sm font-medium text-fg-muted no-underline hover:text-fg aria-[current=true]:bg-surface-2 aria-[current=true]:text-fg";

export function FundamentalsWorkspace({ view, basis, asOfDay }: { view: FundamentalsView; basis: Basis; asOfDay: string | null }) {
  const periods = periodsOf(view, basis);
  const cls = classificationText(view.evidence_classification);
  const coverage = view.coverage as Record<string, unknown>;
  const text = (key: string): string | null => {
    const value = coverage[key];
    return Array.isArray(value) ? (value.length ? value.join(", ") : null) : value === undefined || value === null ? null : String(value);
  };
  const forms = coverage.forms && typeof coverage.forms === "object"
    ? Object.entries(coverage.forms as Record<string, number>).map(([k, n]) => `${n} ${k}`).join(", ") || null : null;
  const span = text("first_period_end") && text("last_period_end") ? `${text("first_period_end")} to ${text("last_period_end")}` : null;
  const ratioOf = (id: string) => (period: FundPeriod) => period.ratios.find((r) => r.ratio_id === id);
  const reasonsFor = (ids: string[]) => distinctReasons(periods.flatMap((p) => p.ratios.filter((r) => ids.includes(r.ratio_id))));
  const hasFilings = view.filings.length > 0;
  const codesOf = (ids: string[]) => periods.flatMap((p) => p.ratios.filter((r) => r.state === "AVAILABLE" && ids.includes(r.ratio_id)).flatMap((r) => r.limitations));

  return (
    <div data-testid="fundamentals-workspace">
      {hasFilings ? (
        <div className="mb-4" data-testid="evidence-classification" data-classification={view.evidence_classification}>
          <StateNotice tone={cls.tone === "ok" ? "neutral" : "warning"} title={cls.label} role="note">
            Figures are shown as the filings on record report them. They are research evidence, not advice.
          </StateNotice>
        </div>
      ) : null}

      <form method="get" className="ui mb-4 flex flex-wrap items-end gap-x-4 gap-y-3" aria-label="Fundamentals view controls">
        <div role="group" aria-label="Period basis" className="inline-flex overflow-hidden rounded-md border border-line bg-surface">
          {(["annual", "quarterly"] as const).map((b) => (
            <Link key={b} href={fundamentalsHref(view.instrument_id, { basis: b, asOfDay })} prefetch={false} title={b === "annual" ? "Annual reports (10-K)" : "Quarterly reports (10-Q)"}
              aria-current={b === basis ? "true" : undefined} data-testid={`basis-${b}`} className={TOGGLE}>{b === "annual" ? "Annual" : "Quarterly"}</Link>
          ))}
        </div>
        {basis === "quarterly" ? <input type="hidden" name="basis" value="quarterly" /> : null}
        <label className="ui flex flex-col gap-1 text-xs font-medium text-fg-muted">As known on
          <input type="date" name="as_of" defaultValue={asOfDay ?? ""} data-testid="as-of-input" title="Leave empty for the latest. A past day shows only what was known then (UTC)."
            className="ui h-8 rounded-md border border-line bg-surface px-2.5 text-sm text-fg" />
        </label>
        <button type="submit" className={buttonClass()}>Apply</button>
        {asOfDay ? <Link href={fundamentalsHref(view.instrument_id, { basis })} prefetch={false} className={buttonClass({ variant: "ghost" })}>Show the latest</Link> : null}
      </form>

      {periods.length === 0 ? (hasFilings ? (
        <StateNotice tone="warning" title={`No ${basis} report is on record`} className="mb-4">
          {basis === "annual" ? "No 10-K was available at this as-of date. Try the quarterly view." : "No 10-Q was available at this as-of date. Try the annual view."}
        </StateNotice>
      ) : null) : (
        <>
          <nav className="scroll-thin sticky top-12 z-20 mb-4 flex gap-1 overflow-x-auto border-b border-line bg-bg py-1.5" aria-label="Fundamentals sections">
            {SECTIONS.map(([id, label]) => (
              <a key={id} href={`#${id}`} className="ui shrink-0 rounded-md px-2.5 py-1 text-sm text-fg-muted no-underline hover:bg-surface-2 hover:text-fg">{label}</a>
            ))}
          </nav>
          <div className="flex flex-col gap-5 [&>section]:scroll-mt-28">
            <Panel id="compare" title="At a glance" description="The main figures over every period on record. The trend line runs from oldest to newest and leaves gaps out.">
              <Matrix caption="Historical comparison" periods={periods} testId="comparison-table" trend>
                {GLANCE.map((id) => (
                  <tr key={id} data-ratio={id}>
                    <th scope="row">{TERM[id] ? <Term id={TERM[id]} align="start">{RATIO_LABELS[id]}</Term> : RATIO_LABELS[id]}</th>
                    {periods.map((p) => <RatioCell key={p.period_end} ratio={ratioOf(id)(p)} period={p} />)}
                    <td><Sparkline values={periods.map((p) => { const r = ratioOf(id)(p); return r?.state === "AVAILABLE" ? r.value : null; })} /></td>
                  </tr>
                ))}
              </Matrix>
              <SubstituteNotes codes={codesOf(GLANCE)} />
            </Panel>

            <Panel id="statements" title="Financial statements" description="As reported. Point at a figure to see its exact value and the filing it comes from.">
              <div className="flex flex-col gap-5">
                {STATEMENT_ORDER.map((statement) => {
                  const names = periods[0].line_items.filter((i) => i.statement === statement).map((i) => i.line_item);
                  if (names.length === 0) return null;
                  return (
                    <div key={statement}>
                      <h3 className="ui m-0 mb-2 text-sm font-semibold text-fg">{STATEMENT_LABELS[statement]}</h3>
                      <Matrix caption={`${STATEMENT_LABELS[statement]} by period`} periods={periods} testId={`statement-${statement}`}>
                        {names.map((name) => (
                          <tr key={name} data-line-item={name}>
                            <th scope="row" className="font-normal">{LINE_ITEM_LABELS[name] ?? name}</th>
                            {seriesOf(periods, (p) => lineItemsOf(p, statement).find((i) => i.line_item === name)).map((cell) => (
                              <LineCell key={cell.period.period_end} item={cell.item} period={cell.period} />
                            ))}
                          </tr>
                        ))}
                      </Matrix>
                    </div>
                  );
                })}
              </div>
              <WhyUnavailable reasons={distinctReasons(periods.flatMap((p) => p.line_items))} />
            </Panel>

            <Panel id="growth" title="Growth and margins" description="Calculated by the platform from the statements, except figures marked as reported.">
              <div className="flex flex-col gap-5">
                {(["growth", "profitability", "per_share"] as const).map((group) => (
                  <div key={group}>
                    <h3 className="ui m-0 mb-2 text-sm font-semibold text-fg">{GROUP_LABELS[group]}</h3>
                    <RatioMatrix view={view} periods={periods} group={group} ratioOf={ratioOf} />
                  </div>
                ))}
              </div>
              <SubstituteNotes codes={codesOf([...view.ratio_groups.growth, ...view.ratio_groups.profitability, ...view.ratio_groups.per_share])} />
              <WhyUnavailable reasons={reasonsFor([...view.ratio_groups.growth, ...view.ratio_groups.profitability, ...view.ratio_groups.per_share])} />
            </Panel>

            <Panel id="valuation" title="Valuation" description="Price compared with one full financial year, never with the last twelve months.">
              {view.market.state === "AVAILABLE" ? <MarketEvidence market={view.market} /> : (
                <div className="mb-4" data-market-state={view.market.state} title={view.market.reason ?? undefined}>
                  <StateNotice tone="blocked" title="No verified price is available" role="note">These ratios need a price that was known at the as-of date. Without one they stay unavailable.</StateNotice>
                </div>
              )}
              <RatioMatrix view={view} periods={periods} group="valuation" ratioOf={ratioOf} />
              <SubstituteNotes codes={codesOf(view.ratio_groups.valuation)} />
              <WhyUnavailable reasons={reasonsFor(view.ratio_groups.valuation)} />
            </Panel>

            <Panel id="balance" title="Debt and liquidity" description="Whether the company can pay what it owes.">
              <RatioMatrix view={view} periods={periods} group="balance_sheet" ratioOf={ratioOf} />
              <SubstituteNotes codes={codesOf(view.ratio_groups.balance_sheet)} />
              <WhyUnavailable reasons={reasonsFor(view.ratio_groups.balance_sheet)} />
            </Panel>

            <Panel id="cashflow" title="Cash flow" description="Free cash flow is operating cash flow minus capital expenditure.">
              <RatioMatrix view={view} periods={periods} group="cash_flow" ratioOf={ratioOf} />
              <SubstituteNotes codes={codesOf(view.ratio_groups.cash_flow)} />
              <WhyUnavailable reasons={reasonsFor(view.ratio_groups.cash_flow)} />
            </Panel>
          </div>
        </>
      )}

      {hasFilings ? (
        <Panel id="provenance" className="mt-5 scroll-mt-28" title="Filings" description="A filing counts only from the moment it was both usable and received here. A correction replaces the original only from its own date.">
          <div className="mb-5">
            <Facts items={[
              { label: "Filings", value: forms ?? text("filing_count") },
              { label: "Facts recorded", value: text("fact_count") },
              { label: "Periods covered", value: span },
              { label: "Latest usable filing", value: <When value={text("latest_research_available_at")} /> },
              { label: "Latest received here", value: <When value={text("latest_ingested_at")} /> },
              { label: "Provider and terms", value: text("providers") },
            ]} />
          </div>
          <Filings filings={view.filings} truncated={view.truncated.filings} />
          {view.truncated.periods ? <p className="ui m-0 mt-2 text-sm text-fg-muted">Only the most recent periods are shown.</p> : null}
        </Panel>
      ) : null}

      <TechnicalDetails summary="Definitions and limits" className="mt-5">
        <dl className="m-0" data-testid="definitions">
          {Object.entries(view.definitions).map(([id, d]) => (
            <div key={id} className="mb-2">
              <dt className="font-medium text-fg">{RATIO_LABELS[id] ?? id} <span className="font-normal text-fg-muted">({d.origin === "PUBLISHED" ? "as reported" : "calculated"})</span></dt>
              <dd className="m-0">{d.formula}{d.notes.length ? `. ${d.notes.join(", ")}` : ""}</dd>
            </div>
          ))}
        </dl>
        <ul className="m-0 mt-3 list-disc pl-4">{view.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
        <p className="num m-0 mt-3 break-all text-xs">As of {view.as_of}. Calculation {view.calculation_version}, concept map {view.concept_map_version}. Content hash {view.content_hash}</p>
      </TechnicalDetails>
    </div>
  );
}

function RatioMatrix({ view, periods, group, ratioOf }: {
  view: FundamentalsView; periods: FundPeriod[]; group: string; ratioOf: (id: string) => (p: FundPeriod) => FundRatio | undefined;
}) {
  return (
    <Matrix caption={`${GROUP_LABELS[group]} by period`} periods={periods} testId={`ratios-${group}`}>
      {(view.ratio_groups[group] ?? []).map((id) => {
        const reported = view.definitions[id]?.origin === "PUBLISHED";
        const label = RATIO_LABELS[id] ?? id;
        return (
          <tr key={id} data-ratio={id} data-origin={view.definitions[id]?.origin}>
            <th scope="row" title={view.definitions[id]?.formula} className="font-normal">
              {TERM[id] ? <Term id={TERM[id]} align="start">{label}</Term> : label}
              {reported && !label.includes("reported") ? <span className="ml-1.5 text-xs text-fg-muted" title="Passed through as reported">reported</span> : null}
            </th>
            {periods.map((p) => <RatioCell key={p.period_end} ratio={ratioOf(id)(p)} period={p} />)}
          </tr>
        );
      })}
    </Matrix>
  );
}

function MarketEvidence({ market }: { market: FundMarket }) {
  const rows: [string, string | undefined][] = [
    ["Bar opened", market.bar_open_at], ["Bar closed", market.observed_at], ["Received here", market.ingested_at],
    ["Basis", `${market.price_basis} / ${market.adjustment}`],
    ["Source", market.source ? `${market.source.provider} / ${market.source.dataset} (${market.source.dataset_version})` : undefined],
    ["Terms and authorization", market.source ? `${market.source.terms_version} / ${market.source.authorization_reference}` : undefined],
    ["Payload SHA-256", market.raw_payload_sha256], ["Observation SHA-256", market.content_sha256],
    ["Oldest price accepted", `${market.max_staleness_days} days (${market.policy_version})`],
  ];
  return (
    <div className="mb-4 flex flex-col gap-4" data-testid="market-evidence" data-market-state={market.state}>
      <Facts items={[
        { label: "Price used", value: `${market.price} ${market.currency}` },
        { label: "Closed on", value: <When value={market.observed_at} /> },
        { label: "Provider", value: market.source?.provider },
      ]} />
      <div>
        <h3 className="ui m-0 mb-1.5 text-sm font-semibold text-fg">What these ratios assume</h3>
        <ul className="ui m-0 list-disc pl-4 text-sm text-fg-muted" data-testid="market-assumptions">{(market.assumptions ?? []).map((a) => <li key={a}>{a}</li>)}</ul>
      </div>
      <TechnicalDetails summary="Where the price comes from">
        <dl className="m-0 grid gap-x-6 gap-y-1.5 sm:grid-cols-[max-content_minmax(0,1fr)]">
          {rows.map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd className="num m-0 break-all text-fg">{v ?? "Not recorded"}</dd></React.Fragment>)}
        </dl>
      </TechnicalDetails>
    </div>
  );
}
