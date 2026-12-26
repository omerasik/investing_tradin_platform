import React from "react";
import Link from "next/link";
import { formatPercent, readableTimestamp } from "../../lib/format-decimal";
import { marketsOf, testHref, verdictWord, type FoundTests } from "../../lib/strategy-log";
import { Button } from "../ui/button";
import { StateNotice } from "../ui/panel";

/** Earlier saved tests of the same rules. With ``asked`` the test waits for the reader's word. */
export function FoundNotice({ found, asked, busy, onContinue }: { found: FoundTests | "UNREADABLE"; asked: boolean; busy: boolean; onContinue: () => void }) {
  if (found === "UNREADABLE") return <p className="ui m-0 text-xs text-fg-muted" data-testid="found-unreadable">Your saved tests could not be read, so it is not known whether you tried these rules before.</p>;
  if (found.total === 0) return null;
  return (
    <StateNotice tone={asked ? "warning" : "neutral"} title={asked ? "You rejected these rules before" : "You tested these rules before"} role={asked ? "alert" : undefined}>
      <ul className="ui m-0 grid list-none gap-2 p-0" data-testid="found-tests">
        {found.tests.map((test) => (
          <li key={test.test_id}>
            <Link href={testHref(test.test_id)} className="font-medium" translate="no">{test.name}</Link>
            <span className="block text-xs text-fg-muted">{verdictWord(test.verdict)}. {marketsOf(test)}, {test.result.data.timeframe}, {readableTimestamp(test.tested_at)?.text}. Shown version: {formatPercent(test.result.build.net_return as string)} in the first part.</span>
            {test.reason ? <span translate="no" className="block whitespace-pre-wrap break-words">{test.reason}</span> : null}
          </li>
        ))}
      </ul>
      {found.total > found.tests.length ? <p className="ui m-0 mt-2 text-xs text-fg-muted">And {found.total - found.tests.length} more.</p> : null}
      {asked ? <Button className="mt-3" disabled={busy} onClick={onContinue} data-testid="test-anyway">Test them anyway</Button> : null}
    </StateNotice>
  );
}
