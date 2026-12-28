"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import {
  EMPTY_FORM, backtestRequest, postJson, resultHref, trialCosts, type BacktestForm, type BacktestOffer,
} from "../../lib/research-results";
import { cn } from "../../lib/cn";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { NumberField, inputClass } from "../ui/number-field";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { TextField } from "../ui/text-field";

const TIMEFRAMES = [["1h", "1 hour"], ["4h", "4 hours"], ["1d", "1 day"]] as const;
const DIRECTIONS: Record<string, string> = { long: "Buy only", short: "Sell short only", both: "Both" };

export function BacktestFormView({ offer }: { offer: BacktestOffer }) {
  const router = useRouter();
  const [form, setForm] = useState<BacktestForm>(EMPTY_FORM);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const set = (part: Partial<BacktestForm>) => setForm((current) => ({ ...current, ...part }));
  const [kind, name] = form.strategy.split(":");
  const template = offer.templates.find((item) => kind === "template" && item.key === name);
  const preset = offer.presets.find((item) => kind === "preset" && item.key === name);
  const field = (id: keyof BacktestForm, label: string, unit?: string, hint?: string) =>
    <NumberField id={`backtest-${id}`} label={label} unit={unit} hint={hint} value={String(form[id])} onChange={(value) => set({ [id]: value })} problems={[]} />;

  async function run(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setProblem(null);
    const answer = await postJson("/api/historical-backtest", JSON.stringify(backtestRequest(form)), "application/json");
    if (answer.ok) { router.push(resultHref(String(answer.value.id))); return; }
    setProblem(answer.message || "The test was not run."); setBusy(false);
  }

  return (
    <form onSubmit={run} className="grid gap-4" data-testid="backtest-form">
      <Panel title="Markets and time" description="Only recorded history that is stored on this computer can be tested.">
        <fieldset className="ui m-0 border-0 p-0">
          <legend className="mb-1 p-0 text-xs font-medium text-fg-muted">Markets</legend>
          <div className="flex flex-wrap gap-3">
            {offer.markets.map((market) => (
              <label key={market.symbol} className="ui flex items-center gap-2 text-sm">
                <input type="checkbox" data-testid={`market-${market.symbol}`} checked={form.markets.includes(market.symbol)}
                  onChange={(event) => set({ markets: event.target.checked ? [...form.markets, market.symbol] : form.markets.filter((item) => item !== market.symbol) })} />
                <span translate="no">{market.symbol}</span><span className="text-xs text-fg-subtle" translate="no">{market.first} – {market.last}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          <TextField id="backtest-start" type="date" label="First day" value={form.start} onChange={(start) => set({ start })} />
          <TextField id="backtest-end" type="date" label="Last day" value={form.end} onChange={(end) => set({ end })} />
          {field("capital", "Starting money", "USDT", "Split in equal parts between the markets.")}
        </div>
        <div className="mt-3"><Choice name="timeframe" legend="Candle length" options={TIMEFRAMES} value={form.timeframe} onChange={(timeframe) => set({ timeframe })} /></div>
      </Panel>
      <Panel title="Strategy">
        <label className="ui block text-xs font-medium text-fg-muted">Rules
          <select data-testid="backtest-strategy" value={form.strategy} className={cn(inputClass, "mt-1 border-line font-sans")}
            onChange={(event) => { const value = event.target.value; const chosen = offer.presets.find((item) => `preset:${item.key}` === value); set({ strategy: value, ...(chosen ? { timeframe: chosen.timeframe } : {}) }); }}>
            <option value="">Choose</option>
            <optgroup label="Set your own numbers">{offer.templates.map((item) => <option key={item.key} value={`template:${item.key}`}>{item.label}</option>)}</optgroup>
            {offer.presets.length ? <optgroup label="Rules of earlier trials">{offer.presets.map((item) => <option key={item.key} value={`preset:${item.key}`}>{item.key}</option>)}</optgroup> : null}
          </select>
        </label>
        {template ? <p className="ui m-0 mt-2 text-sm text-fg-muted">{template.explanation}</p> : null}
        {preset ? (
          <div className="mt-2 grid gap-2">
            <p className="ui m-0 text-sm text-fg-muted">{preset.explanation}</p>
            <p className="ui m-0 text-xs text-fg-muted">These rules carry their own size, stop and waiting time.</p>
            <div><Button onClick={() => set(trialCosts(preset.key))} data-testid="backtest-trial-costs">Use the costs its trial declared</Button></div>
          </div>
        ) : null}
        {template ? (
          <div className="mt-3 grid gap-3">
            <Choice name="direction" legend="Direction" options={offer.directions.map((item) => [item, DIRECTIONS[item] ?? item] as const)} value={form.direction} onChange={(direction) => set({ direction })} />
            <div className="grid gap-3 sm:grid-cols-3">
              {template.lengths.includes("length") ? field("length", "Length", "candles") : null}
              {template.lengths.includes("entry") ? field("entry", "Entry span", "candles") : null}
              {template.lengths.includes("exit") ? field("exit", "Exit span", "candles") : null}
            </div>
            <Choice name="sizing" legend="Position size" options={[["fraction", "Part of the money"], ["risk", "Risk per trade"]] as const} value={form.sizing} onChange={(sizing) => set({ sizing })} />
            <div className="grid gap-3 sm:grid-cols-3">
              {form.sizing === "fraction" ? field("fraction", "Part in a position", "%") : <>{field("risk", "Risk per trade", "%")}{field("maxFraction", "Largest part in a position", "%")}</>}
              {field("stop", "Stop loss", "%", "Empty means none.")}
              {field("target", "Profit target", "%", "Empty means none.")}
              {field("trailing", "Trailing stop", "%", "Empty means none.")}
              {field("holding", "Longest holding", "candles", "Empty means none.")}
              {field("cooldown", "Waiting after an exit", "candles", "Empty means none.")}
            </div>
          </div>
        ) : null}
      </Panel>
      <Panel title="Costs" description="Nothing is filled in for you: the result depends on these numbers. Funding is charged as the exchange published it.">
        <div className="grid gap-3 sm:grid-cols-3">
          {field("fee", "Fee per side", "%")}{field("spread", "Half spread", "%")}{field("slippage", "Slippage", "%")}
        </div>
        <TechnicalDetails summary="Liquidation: maintenance margin (optional)" className="mt-3">
          <p className="ui m-0 mb-2 text-xs">Without it a position is liquidated only when nothing is left, which is the most favourable case.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {field("rate", "Maintenance margin", "%")}
            <TextField id="backtest-source" label="Where you read this number" value={form.source} maxLength={300} onChange={(source) => set({ source })} />
          </div>
        </TechnicalDetails>
      </Panel>
      {problem ? <StateNotice tone="negative" title="The test was not run" role="alert">{problem}</StateNotice> : null}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" size="lg" disabled={busy || !form.markets.length || !form.strategy} data-testid="backtest-run">{busy ? "Calculating" : "Run the test"}</Button>
        <p className="ui m-0 max-w-[60ch] text-xs text-fg-muted">Running it records that this time has been looked at. It can never confirm anything later.</p>
      </div>
    </form>
  );
}
