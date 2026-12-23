"use client";

import React, { useState } from "react";
import { cn } from "../../lib/cn";
import { formatRatio, signOf } from "../../lib/format-decimal";
import { buildOddsRequest, EMPTY_ODDS, LOSS_KINDS, validateOdds, type Odds, type OddsForm } from "../../lib/challenge-odds";
import { readCalculationAnswer, type CalculationAnswer } from "../../lib/rebalance";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { NumberField } from "../ui/number-field";
import { Metric, Panel, StateNotice } from "../ui/panel";

const percent = (value: string) => `${formatRatio(value, 1)}%`;

function Result({ odds }: { odds: Odds }) {
  const lossMakes = signOf(odds.average_trade_percent) !== "positive";
  return (
    <div data-testid="odds-result">
      <div className="px-4 pt-4">
        <div className="text-sm text-fg-muted">Target reached</div>
        <div className="num mt-0.5 text-xl font-semibold text-fg" data-testid="odds-target">{percent(odds.target_reached_percent)}</div>
        <div className="mt-0.5 text-xs text-fg-muted">
          {odds.half_of_targets_by_day === null ? "The target is never reached with these numbers." : `Half of these by trading day ${odds.half_of_targets_by_day} of ${odds.days}.`}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4 px-4 py-4 sm:grid-cols-3">
        <Metric label="Total loss limit broken" value={percent(odds.total_loss_percent)} />
        <Metric label="Daily loss limit broken" value={percent(odds.daily_loss_percent)} />
        <Metric label="Still open at the end" value={percent(odds.open_percent)} />
        <Metric label="Average trade" value={`${signOf(odds.average_trade_percent) === "positive" ? "+" : ""}${formatRatio(odds.average_trade_percent)}%`} hint="Of the starting balance" />
        <Metric label="Break-even win rate" value={percent(odds.break_even_win_rate_percent)} />
      </div>
      {lossMakes ? <StateNotice className="mx-4 mb-4" tone="warning" title="These trades do not gain money on average">A target reached with them is luck, and the average loss continues after it.</StateNotice> : null}
      <DataTable caption="If your win rate were different" className="mb-0 rounded-none border-x-0 border-b-0" testId="odds-table">
        <thead><tr><th scope="col">Win rate</th><th scope="col" className="!text-right">Target reached</th><th scope="col" className="!text-right">A limit broken</th></tr></thead>
        <tbody>
          {odds.win_rates.map((row) => (
            <tr key={row.win_rate_percent} className={cn(row.typed && "bg-surface-2")}>
              <th scope="row" className={cn("num", row.typed ? "font-semibold" : "font-normal")}>{percent(row.win_rate_percent)}{row.typed ? " (yours)" : ""}</th>
              <td className="num text-right">{percent(row.target_percent)}</td>
              <td className="num text-right">{percent(row.loss_percent)}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <ul className="ui m-0 flex list-disc flex-col gap-1 border-t border-line-subtle py-3 pl-8 pr-4 text-xs text-fg-muted">
        {odds.limitations.map((limit) => <li key={limit}>{limit}</li>)}
      </ul>
    </div>
  );
}

/** Rules and results on the left, the odds on the right. The server calculates; the odds disappear as soon as one input changes. */
export function ChallengeOddsWorkspace() {
  const [form, setForm] = useState<OddsForm>(EMPTY_ODDS);
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<Odds> } | null>(null);
  const [busy, setBusy] = useState(false);
  const request = JSON.stringify(buildOddsRequest(form));
  const answer = answered?.request === request ? answered.answer : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const set = <K extends keyof OddsForm>(key: K, value: OddsForm[K]) => setForm((f) => ({ ...f, [key]: value }));
  const problems = (key: keyof OddsForm) => reasons.filter((r) => r.field === key).map((r) => r.message);
  const field = (key: keyof OddsForm, label: string, more: { unit?: string; hint?: string } = {}) => (
    <NumberField id={key} label={label} value={form[key]} onChange={(value) => set(key, value)} problems={problems(key)} {...more} />
  );

  const calculate = async () => {
    setBusy(true);
    let next: CalculationAnswer<Odds>;
    try {
      const response = await fetch("/api/challenge-odds", { method: "POST", headers: { "Content-Type": "application/json" }, body: request });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), validateOdds);
    } catch { next = { kind: "FAILED", message: "The calculation service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <form className="grid min-w-0 gap-5" aria-label="Challenge inputs" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <Panel title="Rules of the challenge" description="Take these from the firm's own document. All percentages are parts of the starting balance.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("target_percent", "Profit target", { unit: "%" })}
            {field("days", "Trading days you have", { hint: "If there is no time limit, type the days you would give it." })}
            {field("total_loss_percent", "Total loss limit", { unit: "%" })}
            <div>
              <Choice name="daily" legend="Is there a daily loss limit?" options={[["PERCENT", "Yes"], ["NONE", "No"]] as const} value={form.daily_loss_kind} onChange={(value) => set("daily_loss_kind", value)} />
              {problems("daily_loss_kind").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
            </div>
            {form.daily_loss_kind === "PERCENT" ? <div className="sm:col-start-2">{field("daily_loss_percent", "Daily loss limit", { unit: "%", hint: "Measured from the balance at the start of the day." })}</div> : null}
            <div className="sm:col-span-2">
              <Choice name="floor" legend="The total loss is measured from" options={LOSS_KINDS} value={form.total_loss_kind} onChange={(value) => set("total_loss_kind", value)} />
              <p className="ui m-0 mt-1 text-2xs text-fg-subtle">Start: the starting balance. Day end: the highest balance at the end of a day. Peak: the highest balance after any trade.</p>
              {problems("total_loss_kind").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
            </div>
          </div>
        </Panel>
        <Panel title="Your trading" description="Take these from your own record, after costs. The result is only as good as these numbers.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("win_rate_percent", "Win rate", { unit: "%", hint: "Winning trades out of 100." })}
            {field("trades_per_day", "Trades per day")}
            {field("gain_percent", "A winning trade gains", { unit: "% of the starting balance" })}
            {field("loss_percent", "A losing trade loses", { unit: "% of the starting balance", hint: "Without a minus sign." })}
          </div>
          <Button type="submit" variant="primary" className="mt-4" disabled={busy} data-testid="calculate-odds">{busy ? "Calculating…" : "Calculate"}</Button>
        </Panel>
      </form>
      <div className="min-w-0 xl:sticky xl:top-16" aria-live="polite">
        <Panel title="Odds" bodyClassName={answer?.kind === "RESULT" ? "p-0" : undefined}>
          {answer?.kind === "RESULT" ? <Result odds={answer.value} />
            : answer?.kind === "REFUSED" ? (
              <StateNotice tone="negative" title="No odds for these numbers"><ul className="m-0 flex list-disc flex-col gap-1 pl-4" data-testid="odds-refused">{answer.reasons.map((r) => <li key={`${r.code}-${r.field}`}>{r.message}</li>)}</ul></StateNotice>
            ) : answer ? <StateNotice tone="warning" title={answer.message} />
              : <p className="ui m-0 text-sm text-fg-muted">{answered ? "You changed a number. Calculate again to see the new odds." : "Fill in the rules and your results, then calculate. The odds appear here."}</p>}
        </Panel>
      </div>
    </div>
  );
}
