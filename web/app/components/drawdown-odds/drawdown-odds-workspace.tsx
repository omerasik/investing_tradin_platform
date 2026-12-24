"use client";

import React, { useState } from "react";
import { cn } from "../../lib/cn";
import { buildFallRequest, chanceWords, EMPTY_FALL, validateFallOdds, type FallForm, type FallOdds } from "../../lib/drawdown-odds";
import { formatRatio, signOf } from "../../lib/format-decimal";
import { readCalculationAnswer, type CalculationAnswer } from "../../lib/rebalance";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { NumberField } from "../ui/number-field";
import { Metric, Panel, StateNotice } from "../ui/panel";

const percent = (value: string) => `${formatRatio(value, 1)}%`;
const signed = (value: string) => `${signOf(value) === "positive" ? "+" : ""}${percent(value)}`;

function Result({ odds }: { odds: FallOdds }) {
  const lossMakes = signOf(odds.average_trade_in_risks) !== "positive";
  const typed = (on: boolean) => cn("num", on ? "font-semibold" : "font-normal");
  return (
    <div data-testid="fall-result">
      <div className="px-4 pt-4">
        <div className="text-sm text-fg-muted">Chance of a fall of {odds.fall_percent}% or more within {odds.trades} {odds.trades === 1 ? "trade" : "trades"}</div>
        <div className="num mt-0.5 text-xl font-semibold text-fg" data-testid="fall-chance">{chanceWords(odds.fall_chance_percent)}</div>
        <div className="mt-0.5 text-xs text-fg-muted">Measured from the highest value your account had reached.</div>
      </div>
      <div className="grid grid-cols-2 gap-4 px-4 py-4">
        <Metric label="Deepest fall in half of all runs" value={`${percent(odds.usual_fall_percent)} or more`} />
        <Metric label="Deepest fall in one of ten runs" value={`${percent(odds.bad_fall_percent)} or more`} />
        <Metric label="Longest losing streak in half of all runs" value={`${odds.usual_losing_streak} or more`} />
        <Metric label="Average trade" value={`${signOf(odds.average_trade_in_risks) === "positive" ? "+" : ""}${formatRatio(odds.average_trade_in_risks)}`} hint="Times the amount you risk" />
      </div>
      {lossMakes ? <StateNotice className="mx-4 mb-4" tone="warning" title="These trades do not gain money on average">A smaller risk only makes the loss slower.</StateNotice> : null}
      <DataTable caption="If you risked more or less on each trade" className="mb-0 rounded-none border-x-0 border-b-0" testId="fall-risks">
        <thead><tr>
          <th scope="col">Risk per trade</th><th scope="col" className="!text-right">Such a fall</th>
          <th scope="col" className="!text-right">Middle result</th><th scope="col" className="!text-right">Ends with a loss</th>
        </tr></thead>
        <tbody>{odds.risks.map((row) => (
          <tr key={row.risk_percent} className={cn(row.typed && "bg-surface-2")}>
            <th scope="row" className={typed(row.typed)}>{row.risk_percent}%{row.typed ? " (yours)" : ""}</th>
            <td className="num text-right">{chanceWords(row.fall_chance_percent)}</td>
            <td className="num text-right">{signed(row.middle_result_percent)}</td>
            <td className="num text-right">{chanceWords(row.end_below_start_percent)}</td>
          </tr>))}
        </tbody>
      </DataTable>
      <p className="ui m-0 px-4 py-2 text-xs text-fg-muted">Half of all runs end above the middle result and half below it.</p>
      <DataTable caption="If your win rate were different" className="mb-0 rounded-none border-x-0 border-b-0" testId="fall-rates">
        <thead><tr><th scope="col">Win rate</th><th scope="col" className="!text-right">Such a fall</th></tr></thead>
        <tbody>{odds.win_rates.map((row) => (
          <tr key={row.win_rate_percent} className={cn(row.typed && "bg-surface-2")}>
            <th scope="row" className={typed(row.typed)}>{percent(row.win_rate_percent)}{row.typed ? " (yours)" : ""}</th>
            <td className="num text-right">{chanceWords(row.fall_chance_percent)}</td>
          </tr>))}
        </tbody>
      </DataTable>
      <ul className="ui m-0 flex list-disc flex-col gap-1 border-t border-line-subtle py-3 pl-8 pr-4 text-xs text-fg-muted">
        {odds.limitations.map((limit) => <li key={limit}>{limit}</li>)}
      </ul>
    </div>
  );
}

/** Your trading on the left, the falls on the right. The server calculates; the answer disappears as soon as one input changes. */
export function DrawdownOddsWorkspace() {
  const [form, setForm] = useState<FallForm>(EMPTY_FALL);
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<FallOdds> } | null>(null);
  const [busy, setBusy] = useState(false);
  const request = JSON.stringify(buildFallRequest(form));
  const answer = answered?.request === request ? answered.answer : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const field = (key: keyof FallForm, label: string, more: { unit?: string; hint?: string } = {}) => (
    <NumberField id={key} label={label} value={form[key]} onChange={(value) => setForm((f) => ({ ...f, [key]: value }))}
      problems={reasons.filter((r) => r.field === key).map((r) => r.message)} {...more} />
  );

  const calculate = async () => {
    setBusy(true);
    let next: CalculationAnswer<FallOdds>;
    try {
      const response = await fetch("/api/drawdown-odds", { method: "POST", headers: { "Content-Type": "application/json" }, body: request });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), validateFallOdds);
    } catch { next = { kind: "FAILED", message: "The calculation service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <form className="min-w-0" aria-label="Your trading" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <Panel title="Your trading" description="Take these from your own record, after costs. The result is only as good as these numbers.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("win_rate_percent", "Win rate", { unit: "%", hint: "Winning trades out of 100." })}
            {field("gain_per_risk", "A winning trade gains", { unit: "times the risk", hint: "2 means: you risk 100 and win 200." })}
            {field("risk_percent", "Risk per trade", { unit: "%", hint: "Part of your account that a losing trade costs." })}
            {field("trades", "Number of trades", { hint: "500 at most." })}
            {field("fall_percent", "A fall you do not want to see", { unit: "%", hint: "From the highest value of your account." })}
          </div>
          <Button type="submit" variant="primary" className="mt-4" disabled={busy} data-testid="calculate-fall">{busy ? "Calculating…" : "Calculate"}</Button>
        </Panel>
      </form>
      <div className="min-w-0 xl:sticky xl:top-16" aria-live="polite">
        <Panel title="Falls" bodyClassName={answer?.kind === "RESULT" ? "p-0" : undefined}>
          {answer?.kind === "RESULT" ? <Result odds={answer.value} />
            : answer?.kind === "REFUSED" ? (
              <StateNotice tone="negative" title="No answer for these numbers"><ul className="m-0 flex list-disc flex-col gap-1 pl-4" data-testid="fall-refused">{answer.reasons.map((r) => <li key={`${r.code}-${r.field}`}>{r.message}</li>)}</ul></StateNotice>
            ) : answer ? <StateNotice tone="warning" title={answer.message} />
              : <p className="ui m-0 text-sm text-fg-muted">{answered ? "You changed a number. Calculate again to see the new falls." : "Fill in your numbers, then calculate. The falls appear here."}</p>}
        </Panel>
      </div>
    </div>
  );
}
