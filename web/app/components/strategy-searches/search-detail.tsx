import React from "react";
import Link from "next/link";
import { cn } from "../../lib/cn";
import { formatPercent, formatShare, readableTimestamp, signOf } from "../../lib/format-decimal";
import { figure, ideaWords, luck, questionWords, reasonWords, ruleLines, searchHref, type SearchDetail, type SearchResult } from "../../lib/strategy-searches";
import { Facts } from "../browse";
import { DataTable } from "../data-table";
import { buttonClass } from "../ui/button";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { day, whole } from "./search-list";

const plainPercent = (value: number | null | undefined) => formatShare(figure(value));
function Percent({ value }: { value: number | null | undefined }) {
  const text = figure(value); const sign = signOf(text);
  return text === null ? <span className="text-fg-muted">None</span> : <span className={cn("num", sign === "positive" && "text-positive-fg", sign === "negative" && "text-negative-fg")}>{formatPercent(text)}</span>;
}

function Rules({ result }: { result: SearchResult }) {
  const lines = ruleLines(result.rules);
  return lines.length ? (
    <dl className="ui m-0 grid gap-1 text-sm">{lines.map(([label, value]) => <div key={label} className="flex flex-wrap gap-x-2"><dt className="text-fg-muted">{label}</dt><dd className="m-0 text-fg">{value}</dd></div>)}</dl>
  ) : <p className="ui m-0 text-sm text-fg-muted">The rules cannot be shown, because the list of ideas changed since this search.</p>;
}

function Questions({ codes }: { codes: string[] }) {
  return codes.length ? <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 text-sm text-fg-muted">{codes.map((code) => <li key={code}>{questionWords(code)}</li>)}</ul> : null;
}

function Candidate({ result, search, open }: { result: SearchResult; search: SearchDetail["search"]; open: boolean }) {
  const { title, direction } = ideaWords(result.hypothesis); const check = result.validation;
  if (!check || !search.validation.opened) return null;
  const rows: [string, React.ReactNode, React.ReactNode][] = [
    ["Result after costs", <Percent key="a" value={result.net_return} />, <Percent key="b" value={check.net_return} />],
    ["Better than being in the market as often", <Percent key="a" value={result.above_the_market} />, <Percent key="b" value={check.above_the_market} />],
    ["Buy and hold", <span key="a" className="text-fg-muted">Not in the report</span>, <Percent key="b" value={search.validation.buy_and_hold.net_return} />],
    ["Deepest fall", plainPercent(result.max_drawdown), plainPercent(check.max_drawdown)],
    ["Trades", result.trades, check.trades],
    ["How often luck does as well", luck(result.p_search), luck(check.p_value)],
    ["Limit for luck", luck(search.search.level), luck(search.validation.level)],
  ];
  return (
    <TechnicalDetails open={open} className="border-line bg-surface" summary={<span data-testid="candidate"><span className="font-semibold text-fg">{title}</span> <span className="font-normal">Check part: <Percent value={check.net_return} /></span></span>}>
      <p className="ui m-0 mb-3 max-w-[80ch] text-xs text-fg-muted">{direction}. {result.reason_to_expect_it}</p>
      <div className="mb-3"><Rules result={result} /></div>
      <DataTable ariaLabel={`Results of ${title}`} className="mb-3">
        <thead><tr><th scope="col">After costs</th><th scope="col" className="!text-right">First part</th><th scope="col" className="!text-right">Check part</th></tr></thead>
        <tbody>{rows.map(([label, first, second]) => <tr key={label}><th scope="row" className="font-normal">{label}</th><td className="num text-right">{first}</td><td className="num text-right">{second}</td></tr>)}</tbody>
      </DataTable>
      <h3 className="ui m-0 mb-2 text-xs font-medium text-fg-muted">What to ask next</h3><Questions codes={result.next} />
    </TechnicalDetails>
  );
}

function Rejected({ detail }: { detail: SearchDetail }) {
  const { rejected, reasons, search } = detail; const id = search.campaign_hash;
  const last = Math.min(rejected.offset + rejected.results.length, rejected.total);
  const all = search.hypotheses - search.candidates;
  const filters: [string | null, string, number][] = [[null, "All", all], ...Object.entries(reasons).map(([code, count]): [string, string, number] => [code, reasonWords(code), count])];
  return (
    <Panel title="Rejected" description="An idea can have several reasons. Each is shown in its best version, so even these figures look better than they are." bodyClassName="p-0" id="rejected">
      <nav aria-label="Reasons" className="flex flex-wrap gap-2 p-4" data-testid="reason-filter">
        {filters.map(([code, label, count]) => <Link key={label} href={`${searchHref(id, code)}#rejected`} aria-current={rejected.reason === code ? "true" : undefined} className={cn(buttonClass({ size: "xs", variant: rejected.reason === code ? "primary" : "secondary" }), "h-auto min-h-7 max-w-full shrink whitespace-normal py-1 text-left")}>{label} ({count})</Link>)}
      </nav>
      <DataTable caption="Rejected ideas" captionHidden testId="rejected-ideas" className="mb-0 rounded-none border-x-0 border-b-0">
        <thead><tr><th scope="col">Idea</th><th scope="col">Why it was rejected</th><th scope="col" className="!text-right">First part</th><th scope="col" className="!text-right">Trades</th><th scope="col" className="!text-right">Luck does as well</th><th scope="col">What to ask next</th></tr></thead>
        <tbody>{rejected.results.map((result) => {
          const { title, direction } = ideaWords(result.hypothesis);
          return (
            <tr key={result.hypothesis}>
              <th scope="row" className="min-w-48 whitespace-normal font-medium">{title}<span className="block text-2xs font-normal text-fg-muted">{direction}{direction ? ", " : ""}{whole(result.variants_tried)} {result.variants_tried === 1 ? "version" : "versions"}</span></th>
              <td className="min-w-56 whitespace-normal">{result.reasons.map(reasonWords).join(". ")}.</td>
              <td className="text-right"><Percent value={result.net_return} /></td>
              <td className="num text-right">{result.trades ?? <span className="text-fg-muted">None</span>}</td>
              <td className="num text-right">{luck(result.p_search) ?? <span className="text-fg-muted">None</span>}</td>
              <td className="min-w-56 whitespace-normal text-fg-muted">{result.next.map(questionWords).join(" ")}</td>
            </tr>
          );
        })}</tbody>
      </DataTable>
      {rejected.total > rejected.limit ? (
        <nav aria-label="Pages of rejected ideas" className="flex flex-wrap items-center justify-between gap-3 border-t border-line-subtle px-4 py-2.5 text-sm text-fg-muted">
          <span>{rejected.results.length ? `${rejected.offset + 1} to ${last}` : "None"} of {rejected.total}</span>
          <span className="flex gap-2">
            {rejected.offset > 0 ? <Link className={buttonClass()} href={`${searchHref(id, rejected.reason, Math.max(0, rejected.offset - rejected.limit))}#rejected`}>Previous</Link> : null}
            {last < rejected.total ? <Link className={buttonClass()} href={`${searchHref(id, rejected.reason, rejected.offset + rejected.limit)}#rejected`}>Next</Link> : null}
          </span>
        </nav>
      ) : null}
    </Panel>
  );
}

function UsedPrices({ detail }: { detail: SearchDetail }) {
  const { search, related } = detail; const { validation } = search;
  return (
    <Panel title="Used prices" description="Every look at the same prices makes a good result easier to find by luck. So each later search on them gets a stricter limit." bodyClassName="p-0">
      <div className="grid gap-4 p-4">
        <Facts items={[
          { label: "Searched (UTC)", value: `${day(search.search.from)} to ${day(search.search.to)}` },
          { label: "Use of these prices", value: `Number ${search.search.use_of_this_window}` },
          { label: "Limit for luck", value: luck(search.search.level) },
          { label: "Kept for the check (UTC)", value: validation.opened ? `${day(validation.from)} to ${day(validation.to)}` : "Never opened, so still unused by this search" },
          ...(validation.opened ? [{ label: "Use of the check prices", value: `Number ${validation.use_of_this_window}` }, { label: "Limit for luck in the check", value: luck(validation.level) }] : []),
        ]} />
        <p className="ui m-0 text-xs text-fg-muted">Tests in the builder and reports you did not add are not counted here.</p>
      </div>
      {related.length ? (
        <DataTable caption="Other searches on these prices" testId="related-searches" className="mb-0 rounded-none border-x-0 border-b-0">
          <thead><tr><th scope="col">Search</th><th scope="col">Prices searched (UTC)</th><th scope="col" className="!text-right">Worth a look</th><th scope="col">Counted</th></tr></thead>
          <tbody>{related.map((row) => <tr key={row.campaign_hash}><th scope="row"><Link href={searchHref(row.campaign_hash)}>Added {day(row.added_at)}</Link></th><td className="whitespace-nowrap">{day(row.search.from)} to {day(row.search.to)}</td><td className="num text-right">{row.candidates}</td><td>{row.uncounted ? "No, neither knew the other" : "No contradiction"}</td></tr>)}</tbody>
        </DataTable>
      ) : null}
    </Panel>
  );
}

const COSTS: [string, string, string][] = [["fee_percent", "Fee per trade", "%"], ["half_spread_percent", "Half the spread", "%"], ["slippage_percent", "Slippage", "%"], ["long_carry_percent_per_year", "Yearly cost of holding", "%"], ["short_carry_percent_per_year", "Yearly cost of a short", "%"]];

export function SearchDetailView({ detail }: { detail: SearchDetail }) {
  const { search, candidates, gates, costs, settings } = detail;
  const share = (name: string) => plainPercent(Number(gates[name]));
  const holes = search.search.holes + (search.validation.opened ? search.validation.holes : 0);
  return (
    <div className="flex flex-col gap-5">
      {search.data === "SYNTHETIC" ? <StateNotice title="Generated prices">This search ran on invented prices. It shows how the search works and says nothing about a real market.</StateNotice> : null}
      {search.uncounted ? <StateNotice tone="warning" title="These prices were used more often than this search knew"><span data-testid="uncounted">{search.uncounted === 1 ? "Another stored search" : `${search.uncounted} other stored searches`} used the same prices, and none counted the other. The limits for luck were too generous, so a good result here proves less. Use one ledger file for all your searches.</span></StateNotice> : null}
      <Panel title="What came out" data-testid="search-outcome">
        <p className="ui m-0 max-w-[80ch] text-sm text-fg">{search.hypotheses} ideas were tried in {whole(search.search.variants_tried)} versions. {search.candidates === 0 ? "None passed every test." : `${search.candidates} passed every test and ${search.candidates === 1 ? "is" : "are"} worth a look.`} {search.validation.opened ? "" : "The check prices stayed closed, because nothing passed the first part."}</p>
        <p className="ui m-0 mt-2 max-w-[80ch] text-sm text-fg-muted">{search.candidates === 0 ? "That is a useful result: these ideas need no second look on these prices." : "Worth a look means just that. It is no advice to trade, and prices that are still to come are the only real proof."}</p>
      </Panel>
      {candidates.length ? <section aria-label="Worth a look" className="grid gap-3"><h2 className="ui m-0 text-base font-semibold text-fg">Worth a look</h2>{candidates.map((result) => <Candidate key={result.hypothesis} result={result} search={search} open={candidates.length <= 3} />)}</section> : null}
      <Rejected detail={detail} />
      <UsedPrices detail={detail} />
      <Panel title="How it was tested">
        <Facts items={[
          ...COSTS.filter(([key]) => !settings.funding || !key.includes("_carry_")).map(([key, label, unit]) => ({ label, value: costs[key] === undefined ? null : `${costs[key]}${unit}` })),
          ...(settings.funding ? [{ label: "Cost of holding", value: "The venue's dated funding payments" }] : []),
          { label: "Chance of one false discovery", value: share("alpha") },
          { label: "Fewest trades", value: gates.minimum_trades },
          { label: "Must survive costs times", value: gates.cost_stress },
          { label: "Similar values that must work too", value: share("minimum_neighbours") },
          { label: "Highest chance of being fitted to the past", value: share("maximum_overfit") },
          { label: "Gaps in the prices", value: holes },
          { label: "Candles with missing minutes", value: detail.incomplete_bars },
        ]} />
        <div className="mt-4">
          <TechnicalDetails>
            <dl className="ui m-0 grid gap-1 break-all text-xs">
              {[["Search", search.campaign_hash], ["Report", search.content_hash], ["Candles", settings.bars], ...(settings.funding ? [["Funding", settings.funding]] : []), ["Versions per idea", settings.variants_per_hypothesis], ["Random draws", settings.draws], ["Seed", settings.seed], ["Folds", settings.folds], ["Program parts", Array.isArray(settings.versions) ? settings.versions.join(", ") : ""], ["Added", readableTimestamp(search.added_at)?.text]].map(([label, value]) => <div key={String(label)}><dt className="inline text-fg-muted">{String(label)}: </dt><dd className="m-0 inline font-mono">{String(value)}</dd></div>)}
            </dl>
          </TechnicalDetails>
        </div>
      </Panel>
    </div>
  );
}
