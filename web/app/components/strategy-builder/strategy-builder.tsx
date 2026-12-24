"use client";

import React, { useState } from "react";
import { cn } from "../../lib/cn";
import { readCalculationAnswer, type CalculationAnswer } from "../../lib/rebalance";
import { buildStrategyRequest, emptyBuilder, EXAMPLES, readable, ruleWords, SIGNALS, validateStrategyTest, type BuilderForm, type Slot, type StrategyTest } from "../../lib/strategy-builder";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { inputClass, NumberField } from "../ui/number-field";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { RuleEditor } from "./rule-editor";
import { SaveTest } from "../strategy-log/save-test";
import { FoundNotice } from "../strategy-log/found-notice";
import { findSavedTests, type FoundTests } from "../../lib/strategy-log";
import { TestResult } from "./test-result";

export type BuilderSeries = { id: string; name: string; source: string; synthetic: boolean; timeframes: string[]; chart: string };
export const TIMEFRAMES: Record<string, string> = { "1m": "1 minute", "1h": "1 hour", "4h": "4 hours", "1d": "1 day" };

/** Rules on the left, what they would have done on the right. The result disappears as soon as one input changes. */
export function StrategyBuilder({ series, initial }: { series: BuilderSeries[]; initial?: BuilderForm }) {
  const [form, setForm] = useState<BuilderForm>(() => initial ?? emptyBuilder(series.length === 1 ? series[0].id : "", ""));
  const [found, setFound] = useState<{ request: string; tests: FoundTests | "UNREADABLE"; asked: boolean } | null>(null);
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<StrategyTest> } | null>(null);
  const [busy, setBusy] = useState(false);
  const built = buildStrategyRequest(form);
  const request = JSON.stringify(built.body);
  const answer = answered?.request === request ? answered.answer : null;
  const earlier = found?.request === request ? found : null;
  const market = series.find((item) => item.id === form.series);
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const set = <K extends keyof BuilderForm>(key: K, value: BuilderForm[K]) => setForm((f) => ({ ...f, [key]: value }));
  const at = (...fields: string[]) => reasons.filter((r) => fields.includes(r.field ?? "")).map((r) => readable(r.message, built.words));
  type TextKey = { [K in keyof BuilderForm]: string extends BuilderForm[K] ? K : never }[keyof BuilderForm];
  const field = (key: TextKey, label: string, more: { unit?: string; hint?: string } = {}, server: string = key) => (
    <NumberField id={key} label={label} value={form[key] as string} onChange={(value) => set(key, value as never)} problems={at(server)} {...more} />
  );
  const ruleFor = (slot: Slot, title: string) => (
    <RuleEditor id={slot} title={title} rule={form[slot]} problems={reasons.filter((r) => r.field?.split(".")[0] === slot).map((r) => readable(r.message, built.words))} onChange={(rule) => set(slot, rule)} />
  );

  // Rules that were rejected before stop here once, with the reason. Every other test runs at once and names its earlier ones.
  const start = async () => {
    setBusy(true);
    const tests = await findSavedTests(built.body.strategy);
    const asked = tests !== "UNREADABLE" && tests.tests.some((test) => test.verdict === "REJECTED");
    setFound({ request, tests, asked });
    if (asked) { setAnswered(null); setBusy(false); return; }
    await run();
  };
  const run = async (chosen?: Record<string, string>) => {
    setBusy(true);
    setFound((old) => (old ? { ...old, asked: false } : old));
    let next: CalculationAnswer<StrategyTest>;
    try {
      const body = chosen ? JSON.stringify(buildStrategyRequest(form, chosen).body) : request;
      const response = await fetch("/api/strategy-builder", { method: "POST", headers: { "Content-Type": "application/json" }, body });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), validateStrategyTest);
      if (next.kind === "FAILED" && response.status >= 404 && response.status !== 422 && response.status !== 429) next = { kind: "FAILED", message: response.status === 404 ? "This price history is no longer available. Reload the page." : "The prices could not be read, so nothing was tested." };
    } catch { next = { kind: "FAILED", message: "The calculation service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <form className="grid min-w-0 gap-5" aria-label="Strategy" onSubmit={(event) => { event.preventDefault(); if (!busy) void start(); }}>
        <Panel title="Prices">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="min-w-0">
              <label htmlFor="series" className="mb-1 block text-xs font-medium text-fg-muted">Market</label>
              <select id="series" data-testid="series" className={cn(inputClass, "border-line font-sans")} value={form.series} onChange={(event) => setForm((f) => ({ ...f, series: event.target.value, timeframe: "" }))}>
                <option value="">Choose</option>
                {series.map((item) => <option key={item.id} value={item.id}>{item.name}{item.synthetic ? " (generated)" : ""}</option>)}
              </select>
              {market ? <p className="ui m-0 mt-1 text-2xs text-fg-subtle">{market.source}</p> : null}
              {at("series").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
            </div>
            <div className="min-w-0">
              <label htmlFor="timeframe" className="mb-1 block text-xs font-medium text-fg-muted">Length of a candle</label>
              <select id="timeframe" data-testid="timeframe" className={cn(inputClass, "border-line font-sans")} value={form.timeframe} disabled={!market} onChange={(event) => set("timeframe", event.target.value)}>
                <option value="">Choose</option>
                {(market?.timeframes ?? []).map((item) => <option key={item} value={item}>{TIMEFRAMES[item] ?? item}</option>)}
              </select>
              <p className="ui m-0 mt-1 text-2xs text-fg-subtle">At most the last 5,000 candles are used.</p>
              {at("timeframe").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
            </div>
          </div>
        </Panel>

        <Panel title="Rules" description="A rule is checked when a candle closes. The trade happens at the open of the next candle.">
          <div className="grid gap-5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-fg-muted">Start from</span>
              {EXAMPLES.map((example) => <Button key={example.id} size="xs" data-testid={`example-${example.id}`} onClick={() => setForm((f) => ({ ...f, ...example.rules, shorts: f.shorts }))}>{example.label}</Button>)}
            </div>
            {ruleFor("long_entry", "Buy when")}
            {ruleFor("long_exit", "Sell when")}
            <label className="flex items-center gap-2 text-sm text-fg">
              <input type="checkbox" data-testid="shorts" checked={form.shorts} onChange={(event) => set("shorts", event.target.checked)} className="ui m-0 size-4 accent-accent" />
              Also bet on falling prices (sell short)
            </label>
            {form.shorts ? <>{ruleFor("short_entry", "Sell short when")}{ruleFor("short_exit", "Buy back when")}</> : null}
            <p className="ui m-0 text-xs text-fg-muted">To compare versions, type several values with commas, such as 10, 20, 50.</p>
            <TechnicalDetails summary="What the signals mean">
              <dl className="ui m-0 grid gap-2">{Object.entries(SIGNALS).map(([key, signal]) => <div key={key}><dt className="font-medium text-fg">{signal.label}</dt><dd className="m-0">{signal.meaning}</dd></div>)}</dl>
            </TechnicalDetails>
          </div>
        </Panel>

        <Panel title="Exits" description="Leave a field empty if you do not use it. Percentages are measured from the entry price; the trailing stop from the best price since.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("stop_loss_percent", "Stop loss", { unit: "%" }, "exits.stop_loss_percent")}
            {field("take_profit_percent", "Profit target", { unit: "%" }, "exits.take_profit_percent")}
            {field("trailing_stop_percent", "Trailing stop", { unit: "%" }, "exits.trailing_stop_percent")}
            {field("max_holding_bars", "Longest holding time", { unit: "candles" }, "exits.max_holding_bars")}
            {field("cooldown_bars", "Pause after a trade", { unit: "candles", hint: "0 for no pause." })}
          </div>
        </Panel>

        <Panel title="Money and costs" description="Take the costs from your broker or exchange. A test without real costs is worth little.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("capital", "Starting amount")}
            {field("check_percent", "Keep the last part for a check", { unit: "%", hint: "Build your rules on the rest. 0 for no check, 50 at most." })}
            <div className="sm:col-span-2"><Choice name="sizing" legend="Size of a position" options={[["share", "Part of the account"], ["risk", "Loss at the stop"]] as const} value={form.sizing} onChange={(value) => set("sizing", value)} /></div>
            {form.sizing === "share" ? field("share_percent", "Part of the account per trade", { unit: "%" }, "sizing.fraction") : field("risk_percent", "Part of the account lost at the stop", { unit: "%", hint: "Needs a stop loss. Never more than the whole account is used." }, "sizing.risk_percent")}
            {at("sizing").map((message) => <p key={message} className="ui m-0 self-end text-xs text-negative-fg">{message}</p>)}
            {field("fee_percent", "Fee per trade", { unit: "%", hint: "For each buy and each sell." })}
            {field("half_spread_percent", "Half the spread", { unit: "%" })}
            {field("slippage_percent", "Slippage", { unit: "%", hint: "How much worse than expected you are filled." })}
            {field("long_carry_percent_per_year", "Yearly cost of holding", { unit: "%", hint: "Funding or interest. 0 if you pay none." })}
            {form.shorts ? field("short_carry_percent_per_year", "Yearly cost of a short", { unit: "%" }) : null}
          </div>
          <Button type="submit" variant="primary" size="md" className="mt-4" disabled={busy} data-testid="run-test">{busy ? "Testing…" : "Test these rules"}</Button>
        </Panel>
      </form>

      <Panel title="Result" className="min-w-0 xl:sticky xl:top-4" bodyClassName="p-0" aria-live="polite" aria-busy={busy}>
        {earlier ? <div className="p-4 pb-0"><FoundNotice found={earlier.tests} asked={earlier.asked} busy={busy} onContinue={() => void run()} /></div> : null}
        {answer?.kind === "RESULT" ? <>
          <TestResult test={answer.value} words={built.words} synthetic={market?.synthetic ?? false} busy={busy} onChoose={(point) => void run(point)} />
          <SaveTest key={answer.value.variant_hash + answer.value.data.candles_sha256 + request} body={buildStrategyRequest(form, answer.value.chosen).body} candles={answer.value.data.candles_sha256}
            name={ruleWords(answer.value.words.long_entry === "never" ? answer.value.words.short_entry : answer.value.words.long_entry, answer.value.chosen)} />
        </> : earlier?.asked ? <div className="pb-4" />
          : <div className="p-4">
            {answer?.kind === "REFUSED" ? (
              <StateNotice tone="warning" title="This cannot be tested yet" role="alert">
                <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4" data-testid="builder-refused">{[...new Set(reasons.map((r) => readable(r.message, built.words)))].map((message) => <li key={message}>{message}</li>)}</ul>
              </StateNotice>
            ) : answer?.kind === "FAILED" ? <StateNotice tone="negative" title="No result" role="alert">{answer.message}</StateNotice>
              : <p className="ui m-0 text-sm text-fg-muted">Choose prices, set your rules and costs, then test. You see the result next to simply buying and holding.</p>}
          </div>}
      </Panel>
    </div>
  );
}
