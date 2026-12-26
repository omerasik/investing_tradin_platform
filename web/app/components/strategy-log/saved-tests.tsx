import React from "react";
import Link from "next/link";
import { cn } from "../../lib/cn";
import { formatPercent, readableTimestamp, signOf } from "../../lib/format-decimal";
import { marketsOf, partsOf, testHref, verdictWord, type SavedTest, type StrategyLog } from "../../lib/strategy-log";
import { DataTable } from "../data-table";
import { buttonClass } from "../ui/button";
import { Panel } from "../ui/panel";

export function Figure({ value }: { value: unknown }) {
  if (typeof value !== "string") return <span className="text-fg-subtle">None</span>;
  const sign = signOf(value);
  return <span className={cn("num", sign === "positive" && "text-positive-fg", sign === "negative" && "text-negative-fg")}>{formatPercent(value)}</span>;
}

function Row({ test }: { test: SavedTest }) {
  const { result } = test; const parts = partsOf(test);
  return (
    <tr data-testid="saved-test">
      <th scope="row" className="whitespace-normal"><Link href={testHref(test.test_id)} className="font-semibold" translate="no">{test.name}</Link><span className="block text-2xs font-normal text-fg-muted">{marketsOf(test)}, {result.data.timeframe}{!result.kind && result.versions > 1 ? `, 1 of ${result.versions} versions` : ""}</span></th>
      <td className="whitespace-nowrap">{readableTimestamp(test.tested_at)?.text}</td>
      <td className="text-right"><Figure value={result.build.net_return} /></td>
      <td className="text-right"><Figure value={result.check?.net_return} />{test.earlier_tests_on_check ? <span className="block text-2xs text-fg-muted">Prices used {test.earlier_tests_on_check === 1 ? "once" : `${test.earlier_tests_on_check} times`} before</span> : null}</td>
      <td className="text-right"><Figure value={(parts.check_hold ?? parts.build_hold).net_return} /><span className="block text-2xs text-fg-muted">{parts.other}</span></td>
      <td className="num text-right">{result.build.trades}</td>
      <td className="max-w-xs whitespace-normal">{verdictWord(test.verdict)}{test.reason ? <span translate="no" className="block break-words text-xs text-fg-muted">{test.reason}</span> : null}</td>
    </tr>
  );
}

export function SavedTests({ log }: { log: StrategyLog }) {
  const last = Math.min(log.offset + log.tests.length, log.total);
  const at = (offset: number) => (offset > 0 ? `/strategy-lab/saved?from=${offset}` : "/strategy-lab/saved");
  if (log.total === 0) return (
    <Panel title="No saved tests yet">
      <p className="ui m-0 mb-3 max-w-[70ch] text-sm text-fg-muted">Test rules in the builder, then save the result with your decision. Rejected ideas belong here too: if you try the same rules again, the builder reminds you.</p>
      <Link href="/strategy-lab/builder" className={buttonClass({ variant: "primary" })}>Open the builder</Link>
    </Panel>
  );
  return (
    <div className="grid gap-4">
      <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted" data-testid="log-summary">{log.total} saved {log.total === 1 ? "test" : "tests"}: {log.rejected} rejected, {log.kept} worth following up, {log.total - log.rejected - log.kept} not decided. The best of many tests always looks better than it is.</p>
      <Panel title="Saved tests" bodyClassName="p-0">
        <DataTable caption="Saved tests" captionHidden testId="saved-tests" className="mb-0 rounded-none border-0">
          <thead><tr><th scope="col">Test</th><th scope="col">Tested (UTC)</th><th scope="col" className="!text-right">First part</th><th scope="col" className="!text-right">Check part</th><th scope="col" className="!text-right">Without rules</th><th scope="col" className="!text-right">Trades</th><th scope="col">Decision</th></tr></thead>
          <tbody>{log.tests.map((test) => <Row key={test.test_id} test={test} />)}</tbody>
        </DataTable>
        {log.total > log.limit ? (
          <nav aria-label="Pages of saved tests" className="flex flex-wrap items-center justify-between gap-3 border-t border-line-subtle px-4 py-2.5 text-sm text-fg-muted">
            <span>{log.tests.length ? `${log.offset + 1} to ${last}` : "None"} of {log.total}</span>
            <span className="flex gap-2">
              {log.offset > 0 ? <Link className={buttonClass()} href={at(Math.max(0, log.offset - log.limit))}>Previous</Link> : null}
              {last < log.total ? <Link className={buttonClass()} href={at(log.offset + log.limit)}>Next</Link> : null}
            </span>
          </nav>
        ) : null}
      </Panel>
      <p className="ui m-0 text-xs text-fg-muted">Results are after costs. Without rules means buying and holding, or equal parts of several markets. It is over the check part, or over the first part when no check was kept. A saved test admits no strategy and nothing is traded.</p>
    </div>
  );
}
