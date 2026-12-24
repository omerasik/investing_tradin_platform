"use client";

import React, { useState } from "react";
import { cn } from "../../lib/cn";
import { buildMarketsRequest, emptyMarketsForm, MAX_MARKETS, SCORES, validateMarketsTest, type MarketsForm, type MarketsTest } from "../../lib/market-strategies";
import { readCalculationAnswer, type CalculationAnswer } from "../../lib/rebalance";
import { SIGNALS } from "../../lib/strategy-builder";
import { findSavedTests, type FoundTests } from "../../lib/strategy-log";
import { FoundNotice } from "../strategy-log/found-notice";
import { SaveTest } from "../strategy-log/save-test";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { inputClass, NumberField } from "../ui/number-field";
import { Panel, StateNotice } from "../ui/panel";
import { MarketsResult } from "./markets-result";
import { TIMEFRAMES, type BuilderSeries } from "./strategy-builder";

const selectClass = cn(inputClass, "border-line font-sans");

/** One account over several markets: rules on the left, the result next to equal parts on the right. It disappears as soon as one input changes. */
export function MarketsBuilder({ series, initial }: { series: BuilderSeries[]; initial?: MarketsForm }) {
  const [form, setForm] = useState<MarketsForm>(() => initial ?? emptyMarketsForm());
  const [found, setFound] = useState<{ request: string; tests: FoundTests | "UNREADABLE"; asked: boolean } | null>(null);
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<MarketsTest> } | null>(null);
  const [busy, setBusy] = useState(false);
  const body = buildMarketsRequest(form);
  const request = JSON.stringify(body);
  const answer = answered?.request === request ? answered.answer : null;
  const earlier = found?.request === request ? found : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const chosen = series.filter((item) => form.markets.includes(item.id));
  // Only lengths that every chosen market has can be tested.
  const lengths = Object.keys(TIMEFRAMES).filter((item) => chosen.length > 0 && chosen.every((market) => market.timeframes.includes(item)));
  const pair = form.kind === "pair";
  const set = <K extends keyof MarketsForm>(key: K, value: MarketsForm[K]) => setForm((f) => ({ ...f, [key]: value }));
  const at = (...fields: string[]) => reasons.filter((r) => fields.some((name) => r.field === name || r.field?.startsWith(`${name}.`))).map((r) => r.message);
  type TextKey = { [K in keyof MarketsForm]: string extends MarketsForm[K] ? K : never }[keyof MarketsForm];
  const field = (key: TextKey, label: string, more: { unit?: string; hint?: string } = {}, server: string = key) => (
    <NumberField id={key} label={label} value={form[key] as string} onChange={(value) => set(key, value as never)} problems={at(server)} {...more} />
  );
  const toggle = (id: string) => setForm((f) => {
    const markets = f.markets.includes(id) ? f.markets.filter((item) => item !== id) : [...f.markets, id];
    return { ...f, markets, timeframe: series.every((item) => !markets.includes(item.id) || item.timeframes.includes(f.timeframe)) ? f.timeframe : "" };
  });

  // Rules that were rejected before stop here once, with the reason. Every other test runs at once and names its earlier ones.
  const start = async () => {
    setBusy(true);
    const tests = await findSavedTests(body.strategy);
    const asked = tests !== "UNREADABLE" && tests.tests.some((test) => test.verdict === "REJECTED");
    setFound({ request, tests, asked });
    if (asked) { setAnswered(null); setBusy(false); return; }
    await run();
  };
  const run = async () => {
    setBusy(true);
    setFound((old) => (old ? { ...old, asked: false } : old));
    let next: CalculationAnswer<MarketsTest>;
    try {
      const response = await fetch("/api/strategy-builder/markets", { method: "POST", headers: { "Content-Type": "application/json" }, body: request });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), (body) => validateMarketsTest(body, form.markets));
      if (next.kind === "FAILED" && response.status >= 404 && response.status !== 422 && response.status !== 429) next = { kind: "FAILED", message: response.status === 404 ? "One of these price histories is no longer available. Reload the page." : "The prices could not be read, so nothing was tested." };
    } catch { next = { kind: "FAILED", message: "The calculation service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <form className="grid min-w-0 gap-5" aria-label="Strategy over several markets" onSubmit={(event) => { event.preventDefault(); if (!busy) void start(); }}>
        <Panel title="Markets" description="You choose these markets today. Markets that failed in the meantime are missing, so results look better than they were.">
          <div className="grid gap-4">
            <fieldset className="ui m-0 min-w-0 border-0 p-0" data-testid="markets">
              <legend className="mb-1 p-0 text-xs font-medium text-fg-muted">{pair ? "Choose two" : `Choose 2 to ${MAX_MARKETS}`} <span className="text-fg-subtle">({form.markets.length} chosen)</span></legend>
              <div className="grid max-h-64 gap-1 overflow-y-auto rounded-md border border-line p-2 sm:grid-cols-2">
                {series.map((item) => (
                  <label key={item.id} className="flex min-w-0 items-start gap-2 rounded-sm px-1 py-1 text-sm text-fg hover:bg-surface-2">
                    <input type="checkbox" className="ui m-0 mt-0.5 size-4 shrink-0 accent-accent" checked={form.markets.includes(item.id)} onChange={() => toggle(item.id)}
                      disabled={!form.markets.includes(item.id) && form.markets.length >= MAX_MARKETS} />
                    <span className="min-w-0"><span className="block break-words">{item.name}{item.synthetic ? " (generated)" : ""}</span><span className="block text-2xs text-fg-subtle">{item.source}</span></span>
                  </label>
                ))}
              </div>
              {at("markets").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
            </fieldset>
            <div className="min-w-0 sm:max-w-xs">
              <label htmlFor="timeframe" className="mb-1 block text-xs font-medium text-fg-muted">Length of a candle</label>
              <select id="timeframe" data-testid="timeframe" className={selectClass} value={form.timeframe} disabled={lengths.length === 0} onChange={(event) => set("timeframe", event.target.value)}>
                <option value="">Choose</option>
                {lengths.map((item) => <option key={item} value={item}>{TIMEFRAMES[item]}</option>)}
              </select>
              <p className="ui m-0 mt-1 text-2xs text-fg-subtle">At most the last 5,000 candles of each market are used.</p>
              {at("timeframe").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
            </div>
          </div>
        </Panel>

        <Panel title="Rules" description="A decision is made when a candle closes. The trades happen at the open of the next candle. The values below are only a starting point.">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2"><Choice name="kind" legend="Kind of strategy" options={[["rotation", "Rank and rotate"], ["pair", "Trade a pair"]] as const} value={form.kind} onChange={(value) => set("kind", value)} /></div>
            {pair ? <>
              <p className="ui m-0 text-xs text-fg-muted sm:col-span-2">The price of one market is divided by the price of the other. When this ratio is unusually high or low, the rules buy the cheap market and sell the expensive one short, with half of the money each.</p>
              {field("pair_length", "Candles for the usual ratio", {}, "length")}
              {field("enter_at", "Open at a distance of", { hint: "In standard deviations from the usual ratio." })}
              {field("leave_at", "Close at a distance of", { hint: "Must be smaller than the distance to open." })}
              {field("give_up_at", "Give up at a distance of", { hint: "Leave empty if you do not use it." })}
              {field("max_holding_bars", "Longest holding time", { unit: "candles", hint: "Leave empty if you do not use it." })}
            </> : <>
              <div className="min-w-0">
                <label htmlFor="score" className="mb-1 block text-xs font-medium text-fg-muted">Rank the markets by</label>
                <select id="score" data-testid="score" className={selectClass} value={form.score} onChange={(event) => set("score", event.target.value)}>
                  {SCORES.map((key) => <option key={key} value={key}>{SIGNALS[key].label}</option>)}
                </select>
                <p className="ui m-0 mt-1 text-2xs text-fg-subtle">{SIGNALS[form.score as (typeof SCORES)[number]].meaning}</p>
                {at("score").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
              </div>
              {field("score_length", "Over how many candles", {}, "features.score")}
              <div className="sm:col-span-2"><Choice name="prefer" legend="Buy the markets with" options={[["highest", "The highest rank"], ["lowest", "The lowest rank"]] as const} value={form.prefer} onChange={(value) => set("prefer", value)} /></div>
              {field("long_count", "How many markets to buy", {}, "long.count")}
              {field("long_keep", "Keep a market down to rank", { hint: "The same number as on the left sells it as soon as it drops out." }, "long.keep")}
              <label className="flex items-center gap-2 text-sm text-fg sm:col-span-2">
                <input type="checkbox" data-testid="shorts" checked={form.shorts} onChange={(event) => set("shorts", event.target.checked)} className="ui m-0 size-4 accent-accent" />
                Also sell short the markets at the other end
              </label>
              {form.shorts ? <>{field("short_count", "How many markets to sell short", {}, "short.count")}{field("short_keep", "Keep a short down to rank", { hint: "Counted from the other end." }, "short.keep")}</> : null}
              {field("every_bars", "Candles between two decisions", {}, "rebalance.every_bars")}
              {field("minimum_markets", "Fewest markets to rank", { hint: "With fewer, nothing is decided." })}
              {field("average_length", "Only with the trend: average over", { unit: "candles", hint: `Buys only above the average price${form.shorts ? " and sells short only below it" : ""}. Leave empty if you do not use it.` }, "features.average")}
              <div className="min-w-0 sm:col-span-2"><Choice name="weighting" legend="Money for each market" options={[["equal", "The same"], ["inverse_volatility", "Less for restless ones"]] as const} value={form.weighting} onChange={(value) => set("weighting", value)} /></div>
              {form.weighting === "inverse_volatility" ? field("volatility_length", "Candles to measure restlessness", {}, "weighting.length") : null}
            </>}
          </div>
        </Panel>

        <Panel title="Money and costs" description="Take the costs from your broker or exchange. They apply to every market alike. A test without real costs is worth little.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("capital", "Starting amount")}
            {field("invested_percent", "Part of the account invested", { unit: "%", hint: "100 at most." }, "invested")}
            {field("check_percent", "Keep the last part for a check", { unit: "%", hint: "Build your rules on the rest. 0 for no check, 50 at most." })}
            {field("fee_percent", "Fee per trade", { unit: "%", hint: "For each buy and each sell." })}
            {field("half_spread_percent", "Half the spread", { unit: "%" })}
            {field("slippage_percent", "Slippage", { unit: "%", hint: "How much worse than expected you are filled." })}
            {field("long_carry_percent_per_year", "Yearly cost of holding", { unit: "%", hint: "Funding or interest. 0 if you pay none." })}
            {pair || form.shorts ? field("short_carry_percent_per_year", "Yearly cost of a short", { unit: "%" }) : null}
          </div>
          <Button type="submit" variant="primary" size="md" className="mt-4" disabled={busy} data-testid="run-test">{busy ? "Testing…" : "Test these rules"}</Button>
        </Panel>
      </form>

      <Panel title="Result" className="min-w-0 xl:sticky xl:top-4" bodyClassName="p-0" aria-live="polite" aria-busy={busy}>
        {earlier ? <div className="p-4 pb-0"><FoundNotice found={earlier.tests} asked={earlier.asked} busy={busy} onContinue={() => void run()} /></div> : null}
        {answer?.kind === "RESULT" ? <>
          <MarketsResult test={answer.value} synthetic={chosen.some((item) => item.synthetic)} />
          <SaveTest key={answer.value.strategy_hash + answer.value.data.candles_sha256 + request} body={body} candles={answer.value.data.candles_sha256}
            name={pair ? `Pair: ${answer.value.markets.map((item) => item.name).join(" against ")}` : `${SIGNALS[form.score as (typeof SCORES)[number]].label}, ${form.score_length} candles, ${form.long_count} of ${form.markets.length} markets`} />
        </> : earlier?.asked ? <div className="pb-4" />
          : <div className="p-4">
            {answer?.kind === "REFUSED" ? (
              <StateNotice tone="warning" title="This cannot be tested yet" role="alert">
                <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4" data-testid="markets-refused">{[...new Set(reasons.map((r) => r.message))].map((message) => <li key={message}>{message}</li>)}</ul>
              </StateNotice>
            ) : answer?.kind === "FAILED" ? <StateNotice tone="negative" title="No result" role="alert">{answer.message}</StateNotice>
              : <p className="ui m-0 text-sm text-fg-muted">Choose markets, set your rules and costs, then test. You see the result next to holding all of the markets in equal parts.</p>}
          </div>}
      </Panel>
    </div>
  );
}
