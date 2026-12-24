"use client";

import React, { useState } from "react";
import Link from "next/link";
import { cn } from "../../lib/cn";
import { chanceWords } from "../../lib/drawdown-odds";
import { formatRatio, signOf } from "../../lib/format-decimal";
import { readCalculationAnswer, type CalculationAnswer } from "../../lib/rebalance";
import { validateStrategyWatch, watchWords, type StrategyWatch } from "../../lib/strategy-watch";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { inputClass } from "../ui/number-field";
import { Metric, Panel, StateNotice } from "../ui/panel";

const percent = (value: string, places = 2) => `${signOf(value) === "positive" ? "+" : ""}${formatRatio(value, places)}%`;
const plain = (value: string, places = 0) => `${formatRatio(value, places)}%`;
const trades = (count: number) => `${count} ${count === 1 ? "trade" : "trades"}`;

function Answer({ watch }: { watch: StrategyWatch }) {
  const words = watchWords(watch); const last = watch.trades.at(-1); const { left_out: left } = watch;
  const omitted = [left.before_the_test ? `${trades(left.before_the_test)} entered on or before the day of the test` : "", left.open ? `${trades(left.open)} still open` : ""].filter(Boolean);
  return (
    <div data-testid="watch-result">
      <div className="px-4"><StateNotice tone={words.tone} title={words.title}><span data-testid="watch-words">{words.text}</span></StateNotice></div>
      <div className="grid grid-cols-2 gap-4 px-4 py-4 md:grid-cols-4">
        <Metric label="Average trade in the test" value={percent(watch.expected.average_percent)} hint={`${trades(watch.expected.trades)}, after costs`} />
        <Metric label="You are behind by" value={last ? plain(last.behind_percent, 2) : "No trades"} hint={last ? "All trades added up. Below zero means ahead." : undefined} />
        <Metric label="Alarm when behind by more than" value={plain(watch.limit_percent, 2)} hint={`At any time within ${trades(watch.watch)}`} />
        <Metric label="So far behind by luck alone" value={watch.as_far_behind_percent === null ? "No trades" : `${chanceWords(watch.as_far_behind_percent)} of cases`} hint={watch.as_far_behind_percent === null ? undefined : "If the strategy did not change"} />
      </div>
      <p className="ui m-0 max-w-[80ch] px-4 pb-4 text-sm text-fg-muted">
        The limit was fixed by the test alone. A strategy that did not change still causes an alarm in about {plain(watch.false_alarms_percent)} of cases.{" "}
        {watch.noticed_percent !== null ? `If this one earned nothing from now on, the alarm would come in ${plain(watch.noticed_percent)} of cases${watch.noticed_after !== null ? `, half of them within ${trades(watch.noticed_after)}` : ""}.` : ""}
        {omitted.length ? ` Not counted: ${omitted.join(" and ")}.` : ""}
      </p>
      {watch.trades.length ? (
        <DataTable caption="Your trades since the test" className="mb-0 max-h-96 rounded-none border-x-0 border-b-0" testId="watch-trades">
          <thead><tr><th scope="col">Closed</th><th scope="col">Market</th><th scope="col" className="!text-right">Result</th><th scope="col" className="!text-right">Behind the test</th></tr></thead>
          <tbody>{watch.trades.map((row, index) => (
            <tr key={row.trade_id} className={cn(watch.alarm_after === index + 1 && "bg-surface-2")}>
              <th scope="row" className="num whitespace-nowrap font-medium">{row.closed_on}</th>
              <td><Link href={`/trade-journal/${row.trade_id}`}>{row.instrument}</Link></td>
              <td className="num text-right">{percent(row.result_percent)}</td>
              <td className="num text-right">{plain(row.behind_percent, 2)}{watch.alarm_after === index + 1 ? " (alarm)" : ""}</td>
            </tr>))}
          </tbody>
        </DataTable>) : null}
      <ul className="ui m-0 flex list-disc flex-col gap-1 border-t border-line-subtle py-3 pl-8 pr-4 text-xs text-fg-muted">
        {[...watch.notes, ...watch.limitations].map((line) => <li key={line}>{line}</li>)}
      </ul>
    </div>
  );
}

/** The trades written down since a test against its own expectation. ``setups`` is null when the journal could not be read. */
export function StillWorking({ testId, setups }: { testId: string; setups: readonly string[] | null }) {
  const [setup, setSetup] = useState(setups?.length === 1 ? setups[0] : "");
  const [answered, setAnswered] = useState<{ setup: string; answer: CalculationAnswer<StrategyWatch> } | null>(null);
  const [busy, setBusy] = useState(false);
  const answer = answered?.setup === setup ? answered.answer : null;

  const compare = async () => {
    setBusy(true);
    let next: CalculationAnswer<StrategyWatch>;
    try {
      const response = await fetch("/api/strategy-watch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ test_id: testId, setup: setup || undefined }) });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), validateStrategyWatch);
      if (next.kind === "FAILED" && response.status >= 500) next = { kind: "FAILED", message: "The trades could not be compared. Try again in a moment." };
      if (next.kind === "FAILED" && response.status === 404) next = { kind: "FAILED", message: "This test or its prices are no longer there. Reload the page." };
    } catch { next = { kind: "FAILED", message: "The calculation service did not answer." }; }
    setBusy(false);
    setAnswered({ setup, answer: next });
  };

  return (
    <Panel title="Is it still working?" description="Compares the trades in your journal since this test with what the test leads you to expect." bodyClassName="p-0" data-testid="still-working">
      <div className="p-4">
        {setups === null ? <StateNotice tone="warning" title="Your trade journal could not be read">Reload the page to try again.</StateNotice>
          : !setups.length ? (
            <StateNotice tone="neutral" title="No closed trades with a setup yet">
              Give every trade of this strategy the same setup in your <Link href="/trade-journal">trade journal</Link>. When the first one is closed, you can compare here.
            </StateNotice>
          ) : (
            <form className="flex flex-wrap items-end gap-3" aria-label="Compare your trades" onSubmit={(event) => { event.preventDefault(); void compare(); }}>
              <div className="min-w-0 flex-1 sm:max-w-xs">
                <label htmlFor="watch-setup" className="mb-1 block text-xs font-medium text-fg-muted">Setup in your trade journal</label>
                <select id="watch-setup" data-testid="watch-setup" className={cn(inputClass, "border-line font-sans")} value={setup} onChange={(event) => setSetup(event.target.value)}>
                  <option value="">Choose a setup</option>
                  {setups.map((name) => <option key={name} value={name}>{name}</option>)}
                </select>
              </div>
              <Button type="submit" variant="primary" disabled={busy} data-testid="watch-compare">{busy ? "Comparing…" : "Compare"}</Button>
            </form>
          )}
      </div>
      <div aria-live="polite">
        {answer?.kind === "RESULT" ? <Answer watch={answer.value} />
          : answer?.kind === "REFUSED" ? <div className="px-4 pb-4"><StateNotice tone="negative" title="No comparison"><ul className="m-0 flex list-disc flex-col gap-1 pl-4" data-testid="watch-refused">{answer.reasons.map((r) => <li key={`${r.code}-${r.field}`}>{r.message}</li>)}</ul></StateNotice></div>
            : answer ? <div className="px-4 pb-4"><StateNotice tone="warning" title={answer.message} /></div> : null}
      </div>
    </Panel>
  );
}
