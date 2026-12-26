"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { formatShare, readableTimestamp } from "../../lib/format-decimal";
import { checkWords, logRefusal, marketsOf, partsOf, settingsOf, verdictWord, type SavedTestHistory } from "../../lib/strategy-log";
import { DataTable } from "../data-table";
import { RemoveItem } from "../revision-log";
import { Comparison, RuleList } from "../strategy-builder/test-result";
import { Button, buttonClass } from "../ui/button";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { DecisionFormView } from "./decision-form";
import { StillWorking } from "./still-working";

const at = (value: string | null) => readableTimestamp(value)?.text ?? "";

export function SavedTestDetail({ history, setups }: { history: SavedTestHistory; setups: readonly string[] | null }) {
  const router = useRouter();
  const { test, revisions } = history;
  const { result, luck_with_tries: luck } = test; const { data } = result; const parts = partsOf(test);
  const identities = result.kind ? [["Strategy", result.strategy_hash], ["Candles", data.candles_sha256], ...result.markets.map((item) => [item.name, `${item.series} (${item.tier_ceiling})`])]
    : [["Strategy", result.strategy_hash], ["Version", result.variant_hash], ["Candles", data.candles_sha256], ["Evidence ceiling", result.data.tier_ceiling]];
  const [mode, setMode] = useState<"DECIDE" | "REMOVE" | null>(null);
  const done = () => { setMode(null); router.refresh(); };
  return (
    <div className="flex flex-col gap-5">
      {test.status === "VOIDED" ? <StateNotice tone="warning" title="This test was removed">{test.void_reason} Its prices still count as used.</StateNotice> : null}
      {mode === "DECIDE" ? (
        <Panel title="Your decision" description="The rules and the result stay as they are.">
          <DecisionFormView key={test.revision} label="Your decision" submit="Save" onDone={done} onCancel={() => setMode(null)} payload={{ action: "change", test_id: test.test_id, expected_revision: test.revision }}
            start={{ name: test.name, verdict: test.verdict ?? "", reason: test.reason ?? "", next_question: test.next_question ?? "" }} />
        </Panel>
      ) : mode === "REMOVE" ? (
        <Panel title="Remove this test">
          <RemoveItem api="/api/strategy-log" item={{ test_id: test.test_id, expected_revision: test.revision }} noun="test" back="/strategy-lab/saved" refusal={logRefusal} onCancel={() => setMode(null)}>
            The test disappears from your list, and the builder no longer reminds you of it. Its history stays stored. Remove it only if it was saved by mistake. A bad result is a reason to reject it, not to remove it.
          </RemoveItem>
        </Panel>
      ) : (
        <div className="flex flex-wrap gap-2">
          {test.status !== "VOIDED" ? <Button variant="primary" onClick={() => setMode("DECIDE")} data-testid="test-decide">{test.verdict ? "Change the decision" : "Decide"}</Button> : null}
          <Link href={`/strategy-lab/${result.kind ? "markets" : "builder"}?from=${test.test_id}`} className={buttonClass()} data-testid="open-in-builder">Open in the builder</Link>
          {test.status !== "VOIDED" ? <Link href={`/strategy-lab/evaluation?test=${test.test_id}`} className={buttonClass()} data-testid="open-evaluation">Try under prop firm rules</Link> : null}
          {test.status !== "VOIDED" ? <Button variant="ghost" onClick={() => setMode("REMOVE")} data-testid="test-remove">Remove</Button> : null}
        </div>
      )}
      <Panel title={verdictWord(test.verdict)} data-testid="test-decision">
        <div className="grid gap-4 text-sm">
          {test.reason ? <div><h3 className="ui m-0 text-xs font-medium text-fg-muted">Why</h3><p translate="no" className="ui m-0 mt-1 max-w-[80ch] whitespace-pre-wrap break-words text-fg">{test.reason}</p></div> : <p className="ui m-0 text-fg-muted">You have not decided about this test yet.</p>}
          {test.next_question ? <div><h3 className="ui m-0 text-xs font-medium text-fg-muted">What to ask next</h3><p className="ui m-0 mt-1 max-w-[80ch] whitespace-pre-wrap break-words text-fg">{test.next_question}</p></div> : null}
        </div>
      </Panel>
      <Panel title="What was tested" description={`${marketsOf(test)}, candles of ${data.timeframe}. Tested ${at(test.tested_at)}.`} bodyClassName="p-0">
        <div className="grid gap-3 p-4">
          {result.kind ? null : <RuleList words={result.words} chosen={result.chosen} />}
          <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-3 md:grid-cols-4" data-testid="test-settings">
            {settingsOf(test).map(([label, value]) => <div key={label} className="min-w-0"><dt className="ui text-xs text-fg-muted">{label}</dt><dd className="ui num m-0 mt-0.5 text-sm text-fg">{value}</dd></div>)}
          </dl>
          <p className="ui m-0 text-xs text-fg-muted">First part: {at(data.build_from)} to {at(data.build_to)}.{data.check_from ? ` Check part: ${at(data.check_from)} to ${at(data.check_to)}.` : ""}{!result.kind && result.versions > 1 ? ` This is one of ${result.versions} versions that were compared.` : ""}</p>
          <StateNotice tone={test.earlier_tests_on_check === 0 ? "neutral" : "warning"} title="What the check is worth"><span data-testid="check-worth">{checkWords(test)}</span></StateNotice>
          {result.kind && result.luck && luck ? (
            <StateNotice tone={luck.tries === 1 ? "neutral" : "warning"} title={result.kind === "pair" ? "Does the ratio come back?" : "Does the ranking help?"}><span data-testid="luck-worth">
              {result.kind === "pair" ? "With the same price moves in a random order" : "With wrong scores"}, {result.luck.as_good} of {result.luck.runs} runs did at least as well.{" "}
              {luck.tries === 1 ? `${result.kind === "pair" ? "A ratio that never comes back" : "A ranking without any skill"} gets this far in about ${formatShare(luck.chance, 0)} of cases. No other rotation or pair was saved on these prices.`
                : `You saved ${luck.tries} different rotations or pairs on these prices. The best of so many gets this far without any skill in up to ${formatShare(luck.chance, 0)} of cases.`} Tries you did not save are not known here.
            </span></StateNotice>
          ) : null}
          {result.notes.length ? <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 text-sm text-fg-muted">{result.notes.map((note) => <li key={note}>{note}</li>)}</ul> : null}
        </div>
        <Comparison test={parts} other={parts.other} />
        <div className="p-4">
          <p className="ui m-0 mb-3 text-xs text-fg-muted">A saved test admits no strategy, and nothing is traded. Open it in the builder to see its account and trades again.</p>
          <TechnicalDetails>
            <dl className="ui m-0 grid gap-1 break-all text-xs">
              {identities.map(([label, value]) => <div key={label}><dt className="inline text-fg-subtle">{label}: </dt><dd className="m-0 inline font-mono">{value}</dd></div>)}
            </dl>
          </TechnicalDetails>
        </div>
      </Panel>
      {test.status !== "VOIDED" ? <StillWorking testId={test.test_id} setups={setups} /> : null}
      <Panel title="History" description="Every version is kept. None can be edited or deleted." bodyClassName="p-0">
        <DataTable caption="Versions of the decision" captionHidden testId="test-history" className="mb-0 rounded-none border-0">
          <thead><tr><th scope="col">Saved (UTC)</th><th scope="col">Name</th><th scope="col">Decision</th></tr></thead>
          <tbody>{revisions.map((row) => (
            <tr key={row.revision}><th scope="row" className="whitespace-nowrap font-medium">{at(row.recorded_at)}</th><td className="whitespace-normal" translate="no">{row.name}</td>
              <td className="whitespace-normal">{row.status === "VOIDED" ? <>Removed: <span translate="no">{row.void_reason}</span></> : verdictWord(row.verdict)}{row.status !== "VOIDED" && row.reason ? <span translate="no" className="block break-words text-xs text-fg-muted">{row.reason}</span> : null}</td></tr>
          ))}</tbody>
        </DataTable>
      </Panel>
    </div>
  );
}
