import React from "react";
import { OUTCOMES, shareRange, type RulesPart, type RulesTest } from "../../lib/evaluation-rules";
import { formatShare } from "../../lib/format-decimal";
import { DataTable } from "../data-table";
import { day } from "../strategy-builder/test-result";
import { StateNotice, TechnicalDetails } from "../ui/panel";

const WORDS: Record<string, string> = Object.fromEntries(OUTCOMES);
const ALWAYS = ["TARGET_REACHED", "MAXIMUM_DRAWDOWN", "DAILY_LOSS", "STILL_OPEN"];
const days = (count: number | null) => (count === null ? "" : count === 1 ? "1 day" : `${count} days`);

function Part({ part, test }: { part: RulesPart; test: RulesTest }) {
  const { at_closes: closes, inside_candles: inside } = part.readings;
  const title = part.name === "build" ? "First part" : "Check part";
  return (
    <section aria-label={title} className="border-t border-line-subtle" data-testid={`rules-${part.name}`}>
      <div className="grid gap-1 px-4 pt-4">
        <h3 className="ui m-0 text-sm font-semibold text-fg">{title}</h3>
        <p className="ui m-0 text-xs text-fg-muted">{day(part.from)} to {day(part.to)}</p>
        <p className="ui m-0 mt-2 text-sm text-fg-muted">Target reached from</p>
        <p className="num m-0 text-xl font-semibold text-fg" data-testid={`rules-${part.name}-target`}>{shareRange(part, "TARGET_REACHED").map((share) => formatShare(share, 0)).join(" to ")} of the first days</p>
        <p className="ui m-0 text-xs text-fg-muted">{part.first_days} first days were tried. Only {part.separate_windows} {part.separate_windows === 1 ? "window" : "windows"} of {days(test.days)} fit next to each other without sharing prices.</p>
      </div>
      <DataTable caption="How the accounts ended" className="mb-0 mt-3 rounded-none border-x-0 border-b-0" testId={`rules-${part.name}-table`}>
        <thead><tr><th scope="col">End</th><th scope="col" className="!text-right">Seen at closes</th><th scope="col" className="!text-right">Seen at the worst point</th><th scope="col" className="!text-right">Usually after</th></tr></thead>
        <tbody>{OUTCOMES.filter(([name]) => ALWAYS.includes(name) || closes.counts[name] || inside.counts[name]).map(([name, label]) => (
          <tr key={name}>
            <th scope="row" className="font-normal">{label}</th>
            <td className="num text-right">{formatShare(closes.shares[name], 0)}</td><td className="num text-right">{formatShare(inside.shares[name], 0)}</td>
            <td className="num text-right">{days(inside.typical_days[name] ?? closes.typical_days[name]) || <span className="text-fg-subtle">None</span>}</td>
          </tr>))}
        </tbody>
      </DataTable>
      <details className="disclosure border-t border-line-subtle">
        <summary className="px-4 py-3 text-sm font-medium text-fg-muted hover:text-fg">{part.attempts.length < part.first_days ? `Last ${part.attempts.length} of ${part.first_days} first days` : "Every first day"}</summary>
        <DataTable ariaLabel={`First days, ${title.toLowerCase()}`} className="mb-0 max-h-96 overflow-y-auto rounded-none border-x-0 border-b-0">
          <thead><tr><th scope="col">First day begins (UTC)</th><th scope="col">Seen at closes</th><th scope="col">Seen at the worst point</th></tr></thead>
          <tbody>{part.attempts.map((item) => (
            <tr key={item.started_at}><td className="num">{item.started_at.slice(0, 16).replace("T", " ")}</td>
              {[item.at_closes, item.inside_candles].map((end, index) => <td key={index}>{WORDS[end.outcome]}{end.days === null ? "" : `, ${days(end.days)}`}</td>)}
            </tr>))}
          </tbody>
        </DataTable>
      </details>
    </section>
  );
}

/** The answer in the order of its importance: whose rules, what to doubt, both parts, limits. */
export function RulesResult({ test, synthetic }: { test: RulesTest; synthetic: boolean }) {
  const { rulebook } = test;
  return (
    <div data-testid="rules-result">
      <div className="grid gap-3 px-4 py-4">
        {rulebook.fictional ? <StateNotice tone="warning" title="Made-up rules">These are not the rules of a firm. Before you pay for an evaluation, repeat this with the firm&apos;s own document.</StateNotice>
          : <p className="ui m-0 break-words text-sm text-fg">{rulebook.firm}, {rulebook.program}. Rules from <a href={String(rulebook.source.document_url)} target="_blank" rel="noopener noreferrer">the document you named</a>, version {rulebook.source.document_version}, read on {rulebook.source.retrieved_on}.</p>}
        {synthetic ? <StateNotice tone="warning" title="Generated prices">These prices are made up. The result shows how the tool works and says nothing about a market.</StateNotice> : null}
        {test.notes.length ? <StateNotice tone="warning" title="Before you trust this"><ul className="ui m-0 flex list-disc flex-col gap-1 pl-4" data-testid="rules-notes">{test.notes.map((note) => <li key={note}>{note}</li>)}</ul></StateNotice> : null}
      </div>
      {[...test.parts].reverse().map((part) => <Part key={part.name} part={part} test={test} />)}
      <div className="grid gap-3 border-t border-line-subtle p-4">
        <p className="ui m-0 text-xs text-fg-muted">Prices are known only per candle. Seen at closes, limits are broken too rarely. Seen at the worst point of every candle, they are broken too often. The truth lies between the two.</p>
        <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 text-xs text-fg-muted" data-testid="rules-limits">{test.limitations.map((limit) => <li key={limit}>{limit}</li>)}</ul>
        <TechnicalDetails>
          <dl className="ui m-0 grid gap-1 break-all text-xs">
            {[["Rules", rulebook.content_hash], ["Strategy version", test.variant_hash], ["Evidence ceiling", test.data.tier_ceiling]].map(([label, value]) => <div key={label}><dt className="inline text-fg-subtle">{label}: </dt><dd className="m-0 inline font-mono">{value}</dd></div>)}
          </dl>
        </TechnicalDetails>
      </div>
    </div>
  );
}
