"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CONDITION_NAMES, DIRECTION_NAMES, EXIT_NAMES, PARAMETER_NAMES, SIGNAL_NAMES, STATE_NAMES, campaignRequest, declaration, duration, emptyForm,
  missing, parameters, problemText, type Campaign, type CampaignForm, type CampaignOptions, type Preview,
} from "../../lib/campaigns";
import { formatCount } from "./numbers";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { NumberField } from "../ui/number-field";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { TextField } from "../ui/text-field";

const moving = (state: string) => state === "RUNNING" || state === "STARTING";

function Checks({ legend, prefix, options, chosen, onChange }: {
  legend: string; prefix: string; options: { key: string; name: string; hint?: string }[]; chosen: string[]; onChange: (next: string[]) => void;
}) {
  return (
    <fieldset className="ui m-0 min-w-0 border-0 p-0">
      <legend className="mb-1 p-0 text-xs font-medium text-fg-muted">{legend}</legend>
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {options.map((item) => (
          <label key={item.key} className="ui flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1 accent-accent" data-testid={`${prefix}-${item.key}`} checked={chosen.includes(item.key)}
              onChange={(event) => onChange(event.target.checked ? [...chosen, item.key] : chosen.filter((key) => key !== item.key))} />
            <span>{item.name}{item.hint ? <span className="block text-xs text-fg-subtle">{item.hint}</span> : null}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function CampaignList({ campaigns }: { campaigns: Campaign[] }) {
  if (!campaigns.length) return <StateNotice title="No campaign yet">Set one up below. Nothing runs until you start it.</StateNotice>;
  return (
    <DataTable caption="Your campaigns" testId="campaign-list">
      <thead><tr><th scope="col">Name</th><th scope="col">State</th><th scope="col" className="text-right">Evaluated</th><th scope="col" className="text-right">All evaluations</th><th scope="col" className="text-right">Passed the fast screen</th></tr></thead>
      <tbody>{campaigns.map((item) => (
        <tr key={item.campaign_hash}>
          <th scope="row"><Link href={`/strategy-lab/campaigns/${item.campaign_hash}`} translate="no">{item.name}</Link></th>
          <td>{STATE_NAMES[item.state]}</td>
          <td className="num text-right">{formatCount(item.completed)}</td>
          <td className="num text-right">{formatCount(item.evaluations)}</td>
          <td className="num text-right">{formatCount(item.passed_screen)}</td>
        </tr>))}</tbody>
    </DataTable>
  );
}

export function CampaignWorkspace({ options, campaigns: first }: { options: CampaignOptions; campaigns: Campaign[] }) {
  const router = useRouter();
  const [campaigns, setCampaigns] = useState(first);
  const [form, setForm] = useState<CampaignForm>(() => emptyForm(options));
  const [preview, setPreview] = useState<{ of: string; value: Preview } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const set = (change: Partial<CampaignForm>) => { setForm((now) => ({ ...now, ...change })); setProblem(null); };
  const declared = useMemo(() => declaration(options, form), [options, form]);
  const written = JSON.stringify(declared);
  const open = preview && preview.of === written ? preview.value : null;
  const gaps = missing(form);
  const running = campaigns.some((item) => moving(item.state));

  useEffect(() => {
    if (!running) return undefined;
    const timer = window.setInterval(async () => {
      const answer = await campaignRequest<{ campaigns: Campaign[] }>("?view=list");
      if (answer.ok) setCampaigns(answer.value.campaigns);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [running]);

  async function count() {
    setBusy(true); setProblem(null);
    const answer = await campaignRequest<Preview>("?action=preview", declared);
    if (answer.ok) setPreview({ of: written, value: answer.value }); else setProblem(problemText(answer.code));
    setBusy(false);
  }
  async function start() {
    setBusy(true); setProblem(null);
    const answer = await campaignRequest<Campaign>("?action=launch", declared);
    if (answer.ok) { router.push(`/strategy-lab/campaigns/${answer.value.campaign_hash}`); return; }
    setProblem(problemText(answer.code)); setBusy(false);
  }

  const field = (key: keyof CampaignForm & string, label: string, unit?: string, hint?: string) => (
    <NumberField id={`campaign-${key}`} label={label} unit={unit} hint={hint} value={String(form[key])} problems={[]} onChange={(value) => set({ [key]: value })} />
  );
  const lengths = options.datasets.filter((item) => item.timeframe === form.timeframe);

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <StateNotice tone="warning" title="Invented test markets only">
        These prices are random and hold no edge, so every good result here is luck. A campaign shows that the research machinery works. It says nothing about real markets, and it approves no strategy.
      </StateNotice>
      <CampaignList campaigns={campaigns} />

      <Panel title="1. Test data" description="Each market is a separate invented price history.">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
          <Checks legend="Markets" prefix="market" options={options.markets.map((item) => ({ key: item.market, name: item.market }))} chosen={form.markets} onChange={(markets) => set({ markets })} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Choice name="timeframe" legend="Candle length" options={[["1h", "1 hour"], ["4h", "4 hours"], ["1d", "1 day"]] as const} value={form.timeframe} onChange={(timeframe) => set({ timeframe })} />
            <Choice name="bars" legend="Length of the history" options={lengths.map((item) => [String(item.bars), `${formatCount(item.bars)} candles`] as const)} value={String(form.bars)} onChange={(bars) => set({ bars: Number(bars) })} />
          </div>
        </div>
      </Panel>

      <Panel title="2. Strategies" description="Every combination of your choices is one strategy rule. Each rule has many parameter configurations.">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          <Checks legend="Signal: why to enter" prefix="signal" chosen={form.signals} onChange={(signals) => set({ signals })}
            options={options.signals.map((item) => ({ key: item.key, name: SIGNAL_NAMES[item.key]?.[0] ?? item.key, hint: SIGNAL_NAMES[item.key]?.[1] }))} />
          <Checks legend="Filter: when a signal counts" prefix="condition" chosen={form.conditions} onChange={(conditions) => set({ conditions })}
            options={options.conditions.map((item) => ({ key: item.key, name: CONDITION_NAMES[item.key] ?? item.key }))} />
          <Checks legend="Way out" prefix="exit" chosen={form.exits} onChange={(exits) => set({ exits })}
            options={options.exits.map((item) => ({ key: item.key, name: EXIT_NAMES[item.key] ?? item.key }))} />
          <Checks legend="Direction" prefix="direction" chosen={form.directions} onChange={(directions) => set({ directions })}
            options={options.directions.map((key) => ({ key, name: DIRECTION_NAMES[key] ?? key }))} />
        </div>
      </Panel>

      <Panel title="3. Costs and smallest sample" description="Nothing is filled in for you: the result depends on these numbers.">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
          <div className="grid gap-3 sm:grid-cols-3">
            {field("fee", "Fee per side", "%")}{field("spread", "Half spread", "%")}{field("slippage", "Slippage", "%")}
            {field("carryLong", "Cost of holding a purchase", "% a year")}{field("carryShort", "Cost of holding a short sale", "% a year")}
            {field("minimumTrades", "Smallest number of trades", undefined, "A result with fewer trades is rejected.")}
          </div>
          <div><Button data-testid="campaign-example-costs" onClick={() => set({ fee: "0.05", spread: "0.01", slippage: "0.02", carryLong: "0", carryShort: "0" })}>Fill in example costs</Button></div>
        </div>
      </Panel>

      <TechnicalDetails summary="Advanced settings">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <TextField id="campaign-name" label="Name of the campaign" value={form.name} maxLength={80} onChange={(name) => set({ name })} />
            {field("sample", "Configurations per strategy", undefined, "Empty means all of them. A number takes a fixed random part.")}
            {field("seed", "Random seed")}
            {field("exactChecks", "Exact tests at the end", undefined, "How many results the exact engine repeats.")}
          </div>
          <fieldset className="ui m-0 border-0 p-0">
            <legend className="mb-1 p-0 text-xs font-medium text-fg-muted">Parameter values</legend>
            <p className="ui m-0 mb-2 text-xs text-fg-muted">Leave empty to use the listed values. Write your own as 5,10,20 or as from:to:step.</p>
            <div className="grid gap-3 sm:grid-cols-3">
              {parameters(options, form).map((item) => (
                <NumberField key={item.name} id={`campaign-range-${item.name}`} label={PARAMETER_NAMES[item.name] ?? item.name} numeric={false} maxLength={200}
                  placeholder={item.values.join(",")} value={form.ranges[item.name] ?? ""} problems={[]}
                  onChange={(value) => set({ ranges: { ...form.ranges, [item.name]: value } })} />
              ))}
            </div>
          </fieldset>
          <fieldset className="ui m-0 border-0 p-0">
            <legend className="mb-1 p-0 text-xs font-medium text-fg-muted">Limits of the run</legend>
            <div className="grid gap-3 sm:grid-cols-3">
              {field("maxSettings", "Most configurations")}{field("maxEvaluations", "Most evaluations")}
              {field("workers", "Processors used", undefined, "At most as many as this computer has.")}
              {field("memory", "Most memory", "MB")}{field("storage", "Most disk space", "MB")}{field("minutes", "Longest run", "minutes", "Empty means no limit.")}
            </div>
          </fieldset>
        </div>
      </TechnicalDetails>

      {gaps.length ? <StateNotice title="Still needed" role="status"><ul className="m-0 pl-5">{gaps.map((gap) => <li key={gap}>{gap}</li>)}</ul></StateNotice> : null}
      {problem ? <StateNotice tone="negative" title="Not accepted" role="alert">{problem}</StateNotice> : null}

      <Panel title="4. Preview and start">
        {open ? (
          <div className="grid grid-cols-[minmax(0,1fr)] gap-4" data-testid="campaign-preview">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <Metric label="Strategy rules" value={formatCount(open.counts.strategy_hypotheses)} hint="Rules that differ" />
              <Metric label="Parameter configurations" value={formatCount(open.counts.settings)} hint="Rules with their numbers" />
              <Metric label="Fast screening evaluations" value={formatCount(open.counts.evaluations)} hint={`Each configuration on ${open.counts.datasets} test histories`} />
              <Metric label="Exact backtests" value={formatCount(open.exact_checks)} hint="Repeated at the end to check the fast engine" />
            </div>
            <p className="ui m-0 text-sm text-fg-muted" data-testid="campaign-estimate">
              {open.estimate ? `Expected time about ${duration(open.estimate.seconds)}, from the measured speed of your earlier campaign. Your machine and choices can change it.`
                : "No campaign has finished here yet, so there is no measured speed and no time estimate."}
            </p>
            {open.state ? <p className="ui m-0 text-sm text-fg-muted">This exact campaign is already stored. Starting it continues or opens it, and repeats nothing.</p> : null}
          </div>
        ) : <p className="ui m-0 text-sm text-fg-muted">Count first. Counting evaluates nothing.</p>}
        <div className="mt-3 flex flex-wrap gap-3">
          <Button data-testid="campaign-count" disabled={busy || gaps.length > 0} onClick={count}>{busy ? "Working" : "Count what it asks for"}</Button>
          <Button variant="primary" data-testid="campaign-start" disabled={busy || !open} onClick={start}>Start the campaign</Button>
        </div>
      </Panel>
    </div>
  );
}
