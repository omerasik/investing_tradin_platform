import React from "react";
import { DataTable } from "../data-table";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { Term } from "../ui/tip";
import { cn } from "../../lib/cn";
import { formatPercent, formatPrice, formatRatio, readableTimestamp, signOf, subtractDecimal, trimDecimal } from "../../lib/format-decimal";
import { problemWords, unavailableWords, type Performance, type PortfolioPerformance } from "../../lib/portfolio-performance";

const day = (value: string) => readableTimestamp(`${value}T00:00:00Z`)?.text ?? value;
const toneOf = (value: string) => (signOf(value) === "positive" ? "text-up" : signOf(value) === "negative" ? "text-down" : "text-fg");
const SHOWN_DAYS = 60;
const WIDTH = 600, HEIGHT = 140, PAD = 4;

/** What 100 at the start became. Floats place pixels only; a day without a value leaves a gap. */
function GrowthLine({ days, from, to }: { days: Performance["days"]; from: string; to: string }) {
  const counted = days.filter((row) => row.day >= from && row.day <= to);
  const points = counted.map((row) => (row.growth === null ? null : Number(row.growth) * 100));
  const known = points.filter((v): v is number => v !== null);
  if (known.length < 2) return null;
  const low = Math.min(100, ...known), high = Math.max(100, ...known), span = high - low || 1;
  const x = (i: number) => PAD + (i * (WIDTH - 2 * PAD)) / (points.length - 1);
  const y = (v: number) => HEIGHT - PAD - ((v - low) * (HEIGHT - 2 * PAD)) / span;
  const path = points.map((v, i) => (v === null ? "" : `${i > 0 && points[i - 1] !== null ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`)).join("");
  return (
    <figure className="m-0" data-testid="growth-line">
      <figcaption className="ui mb-1 flex justify-between gap-3 text-xs text-fg-muted"><span>What 100 at the start became</span><span className="num">{low.toFixed(2)} to {high.toFixed(2)}</span></figcaption>
      <svg role="img" aria-label={`What 100 at the start became, ${day(counted[0].day)} to ${day(counted[counted.length - 1].day)}: between ${low.toFixed(2)} and ${high.toFixed(2)}, last ${known[known.length - 1].toFixed(2)}.`}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" className="block h-36 w-full text-accent-fg">
        <line x1="0" x2={WIDTH} y1={y(100)} y2={y(100)} className="stroke-line-strong" strokeWidth="1" strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
        <path d={path} fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </svg>
      <p className="ui m-0 mt-1 flex justify-between gap-3 text-xs text-fg-muted"><span>{day(counted[0].day)}</span><span>{day(counted[counted.length - 1].day)}</span></p>
    </figure>
  );
}

function Figures({ p, currency }: { p: Performance; currency: string }) {
  const valued = p.days.filter((row) => row.value !== null).at(-1);
  return (
    <div className="flex flex-wrap items-end gap-x-10 gap-y-4">
      {p.period_return !== null && p.start && p.end ? (
        <div data-testid="time-return">
          <p className="ui m-0 text-sm text-fg-muted"><Term id="time-weighted-return" align="start">Return of the portfolio</Term></p>
          <p className="ui m-0 mt-1 text-lg font-semibold" title={p.period_return}>
            <span className={cn("num", toneOf(p.period_return))}>{formatPercent(p.period_return)}</span>
            <span className="ml-2 text-xs font-normal text-fg-muted">{p.annual_return !== null ? `${formatPercent(p.annual_return)} a year, ` : ""}{day(p.start)} to {day(p.end)}</span>
          </p>
        </div>
      ) : null}
      {p.deepest_fall !== null ? (
        <div data-testid="deepest-fall">
          <p className="ui m-0 text-sm text-fg-muted"><Term id="drawdown">Deepest fall</Term></p>
          <p className="ui num m-0 mt-1 text-lg font-semibold text-fg" title={p.deepest_fall}>{signOf(p.deepest_fall) === "zero" ? "None" : formatPercent(`-${p.deepest_fall}`)}</p>
        </div>
      ) : null}
      {valued?.value ? (
        <div data-testid="closing-value">
          <p className="ui m-0 text-sm text-fg-muted">Value at the close of {day(valued.day)}</p>
          <p className="ui num m-0 mt-1 text-lg font-semibold text-fg" title={valued.value}>{formatRatio(valued.value)} <span className="text-xs font-normal text-fg-muted">{currency}</span></p>
        </div>
      ) : null}
    </div>
  );
}

function AtTheClose({ p, currency }: { p: Performance; currency: string }) {
  if (p.holdings.length === 0) return null;
  const unknown = <span className="text-fg-muted" aria-label="Not known">–</span>;
  return (
    <DataTable caption={`Holdings at the close of ${day(p.source.last)}`} testId="closes-table" className="mb-0">
      <thead><tr>
        <th scope="col">Holding</th><th scope="col" className="!text-right">Quantity</th><th scope="col" className="!text-right">Close</th>
        <th scope="col" className="!text-right">Value ({currency})</th><th scope="col" className="!text-right">Against what it cost</th>
      </tr></thead>
      <tbody>
        {p.holdings.map((row) => (
          <tr key={row.symbol}>
            <th scope="row" className="font-semibold">{row.symbol}</th>
            <td className="num text-right">{trimDecimal(row.quantity)}</td>
            <td className="num text-right" title={row.close ?? undefined}>{formatPrice(row.close) ?? <span className="text-fg-muted">No price</span>}</td>
            <td className="num text-right" title={row.value ?? undefined}>{formatRatio(row.value) ?? unknown}</td>
            <td className="num text-right" title={row.gain ?? undefined}>{row.gain === null ? unknown : <span className={toneOf(row.gain)}>{signOf(row.gain) === "positive" ? "+" : ""}{formatRatio(row.gain)}</span>}</td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

function Funds({ p }: { p: Performance }) {
  if (p.period_return === null || p.funds.length === 0) return null;
  return (
    <div data-testid="funds">
      <DataTable caption="Funds over the same days" captionHidden testId="funds-table" className="mb-0">
        <thead><tr><th scope="col">Same days, dividends included</th><th scope="col" className="!text-right">Return</th><th scope="col" className="!text-right">Your portfolio against it</th></tr></thead>
        <tbody>
          {p.funds.map((fund) => {
            const gap = subtractDecimal(p.period_return, fund.period_return);
            return (
              <tr key={fund.symbol}>
                <th scope="row" className="font-semibold">{fund.symbol}</th>
                <td className="num text-right" title={fund.period_return ?? undefined}>{formatPercent(fund.period_return) ?? <span className="text-fg-muted">A price is missing</span>}</td>
                <td className="num text-right" title={gap ?? undefined}>{gap === null ? <span className="text-fg-muted" aria-label="Not known">–</span> : <><span className={toneOf(gap)}>{formatPercent(gap)?.replace("%", "")}</span> points</>}</td>
              </tr>
            );
          })}
        </tbody>
      </DataTable>
    </div>
  );
}

function Notes({ p, currency }: { p: Performance; currency: string }) {
  const notes: string[] = [];
  if (signOf(p.dividends_listed) === "positive" || signOf(p.dividends_entered) === "positive") notes.push(
    `Dividends in these days: you recorded ${formatRatio(p.dividends_entered)} ${currency}, the price source lists ${formatRatio(p.dividends_listed)} ${currency} before tax for what you held. One that you did not record is missing in the return.`);
  if (p.entries_after_the_end > 0) notes.push(`${p.entries_after_the_end === 1 ? "One entry is" : `${p.entries_after_the_end} entries are`} newer than the last recorded price and not in here yet.`);
  if (!p.from_first_entry && p.start) notes.push(`Your entries began before the recorded prices. The return counts from ${day(p.start)}.`);
  const empty = p.days.filter((row) => row.value === null).length;
  if (empty > 0) notes.push(`${empty === 1 ? "One day has" : `${empty} days have`} no value, because a price is missing. It is left empty.`);
  if (notes.length === 0) return null;
  return <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 text-sm text-fg-muted" data-testid="performance-notes">{notes.map((note) => <li key={note}>{note}</li>)}</ul>;
}

function DayByDay({ p, currency }: { p: Performance; currency: string }) {
  if (p.days.length === 0) return null;
  const rows = p.days.slice(-SHOWN_DAYS).reverse();
  return (
    <TechnicalDetails summary="Day by day">
      <DataTable caption="Value of the portfolio at every close" captionHidden testId="days-table" className="mb-0">
        <thead><tr><th scope="col">Day</th><th scope="col" className="!text-right">Value ({currency})</th><th scope="col" className="!text-right">100 at the start became</th></tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.day}>
              <th scope="row" className="whitespace-nowrap font-normal">{day(row.day)}</th>
              <td className="num text-right" title={row.value ?? undefined}>{formatRatio(row.value) ?? <span className="text-fg-muted">No price</span>}</td>
              <td className="num text-right" title={row.growth ?? undefined}>{row.growth === null ? <span className="text-fg-muted" aria-label="Not known">–</span> : (Number(row.growth) * 100).toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      {p.days.length > rows.length ? <p className="mb-0 mt-2 text-xs">The last {SHOWN_DAYS} of {p.days.length} trading days.</p> : null}
    </TechnicalDetails>
  );
}

/** How the portfolio did on recorded closing prices, apart from the prices the user typed. */
export function PortfolioPerformancePanel({ result, problem }: { result: PortfolioPerformance | null; problem: string | null }) {
  const p = result?.performance ?? null;
  const missing = result?.unavailable_reason ? unavailableWords(result.unavailable_reason) : null;
  return (
    <Panel title="How it went" description="Your entries at the closing price of every trading day. Money you add or take out is not counted as a gain or a loss." data-testid="performance" bodyClassName="grid grid-cols-[minmax(0,1fr)] gap-4">
      {problem ? <StateNotice tone="warning" title="This could not be read" role="status">{problem} Reload the page to try again.</StateNotice> : null}
      {missing ? <div data-testid="performance-unavailable" title={result?.unavailable_reason ?? undefined}><p className="ui m-0 text-sm font-medium text-fg">{missing.title}</p><p className="ui m-0 mt-1 max-w-[80ch] text-sm text-fg-muted">{missing.text}</p></div> : null}
      {p && result ? (
        <>
          {p.source.invented ? <StateNotice tone="warning" title="Invented prices" role="status">These prices are made up to try the page. They say nothing about a real share.</StateNotice> : null}
          {p.problem ? <div data-testid="performance-problem" title={p.problem.code}><StateNotice tone="warning" title="No return yet" role="status">{problemWords(p.problem, day)}</StateNotice></div> : null}
          <Figures p={p} currency={result.currency} />
          {p.period_return !== null && p.start && p.end ? <GrowthLine days={p.days} from={p.start} to={p.end} /> : null}
          <AtTheClose p={p} currency={result.currency} />
          <Funds p={p} />
          <Notes p={p} currency={result.currency} />
          <DayByDay p={p} currency={result.currency} />
          <p className="ui m-0 border-t border-line-subtle pt-3 text-xs text-fg-muted" data-testid="performance-source">
            {p.source.invented ? "Invented closing prices" : `Closing prices from ${p.source.provider}`}, {day(p.source.first)} to {day(p.source.last)}, recorded {readableTimestamp(p.source.fetched_at)?.text ?? p.source.fetched_at}. Past results do not tell what comes next.
          </p>
        </>
      ) : null}
    </Panel>
  );
}
