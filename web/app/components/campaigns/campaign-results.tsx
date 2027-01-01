"use client";

import React, { useEffect, useState } from "react";
import {
  LUCK_NAMES, REJECTION_NAMES, SIGNAL_NAMES, SORT_NAMES, campaignRequest, problemText, share, type CampaignDetail, type Check, type Group, type Page, type Setting,
} from "../../lib/campaigns";
import { formatShare } from "../../lib/format-decimal";
import { cn } from "../../lib/cn";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { Change } from "../ui/change";
import { inputClass } from "../ui/number-field";
import { Panel, StateNotice } from "../ui/panel";
import { CheckDetail } from "./check-detail";
import { formatCount } from "./numbers";

const PAGE = 25;
const ratio = (value: number | null) => (value === null ? "Not defined" : value.toFixed(2));
const winShare = (row: Setting) => (row.trades ? formatShare((row.wins / row.trades).toFixed(6), 0) : "No trade");
const id = (row: Setting) => `${row.setting_id}|${row.market}|${row.timeframe}`;

function Select({ label, value, onChange, options, testId }: { label: string; value: string; onChange: (value: string) => void; options: (readonly [string, string])[]; testId: string }) {
  return (
    <label className="ui block min-w-0 text-xs font-medium text-fg-muted">{label}
      <select data-testid={testId} value={value} className={cn(inputClass, "mt-1 border-line font-sans")} onChange={(event) => onChange(event.target.value)}>
        {options.map(([option, name]) => <option key={option} value={option}>{name}</option>)}
      </select>
    </label>
  );
}

function figures(row: Setting): [string, React.ReactNode][] {
  return [
    ["Past return", <Change key="n" fraction={share(row.net_return)} />], ["Deepest fall", formatShare(share(row.max_drawdown)) ?? "Not available"],
    ["Steadiness (Sharpe ratio)", ratio(row.sharpe)], ["Trades", formatCount(row.trades)], ["Winning trades", winShare(row)],
    ["Trading costs paid", formatShare(share(row.trading_cost)) ?? "Not available"],
  ];
}

export function CampaignResults({ campaign, onChecked }: { campaign: CampaignDetail; onChecked: () => void }) {
  const key = campaign.campaign_hash;
  const [filter, setFilter] = useState({ sort: "return_over_drawdown", family: "", market: "", timeframe: "", outcome: "", offset: 0 });
  const [page, setPage] = useState<Page | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [picked, setPicked] = useState<Setting[]>([]);
  const [check, setCheck] = useState<Check | null>(null);
  const [checking, setChecking] = useState<string | null>(null);
  const [groups, setGroups] = useState<{ by: string; groups: Group[] } | null>(null);
  const change = (next: Partial<typeof filter>) => setFilter((now) => ({ ...now, offset: 0, ...next }));
  const finished = campaign.state === "COMPLETED";
  const tested = Boolean(campaign.report?.luck);

  const [again, setAgain] = useState(0);
  // A running campaign is read again when asked, not on every step: each read orders all stored results.
  useEffect(() => {
    let current = true;
    const query = new URLSearchParams({ view: "results", campaign: key, limit: String(PAGE) });
    for (const [name, value] of Object.entries(filter)) if (value !== "") query.set(name, String(value));
    void campaignRequest<Page>(`?${query}`).then((answer) => {
      if (!current) return;
      if (answer.ok) { setPage(answer.value); setProblem(null); } else setProblem(problemText(answer.code));
    });
    return () => { current = false; };
  }, [key, filter, finished, again]);

  async function exact(row: Setting) {
    setChecking(id(row)); setProblem(null);
    const answer = await campaignRequest<Check>(`?action=verify&campaign=${key}`, { market: row.market, timeframe: row.timeframe, strategy_hash: row.strategy_hash, index: row.index });
    if (answer.ok) { setCheck(answer.value); onChecked(); } else setProblem(problemText(answer.code));
    setChecking(null);
  }
  async function compare(by: string) {
    const answer = await campaignRequest<{ by: string; groups: Group[] }>(`?view=compare&campaign=${key}&by=${by}`);
    if (answer.ok) setGroups(answer.value); else setProblem(problemText(answer.code));
  }

  const counts = campaign.counts;
  const all = ["", "All"] as const;
  return (
    <Panel title="Results" description="The order only sorts the list. Among many configurations the highest past return is high by luck, not because it is best.">
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <Select testId="results-sort" label="Order by" value={filter.sort} onChange={(sort) => change({ sort })} options={Object.entries(SORT_NAMES).filter(([key]) => tested || key !== "luck")} />
          <Select testId="results-outcome" label="Fast screen" value={filter.outcome} onChange={(outcome) => change({ outcome })} options={[all, ["PASSED_SCREEN", "Passed"], ["REJECTED", "Rejected"]]} />
          <Select testId="results-family" label="Signal" value={filter.family} onChange={(family) => change({ family })} options={[all, ...(counts.families ?? []).map((item) => [item, SIGNAL_NAMES[item]?.[0] ?? item] as const)]} />
          <Select testId="results-market" label="Market" value={filter.market} onChange={(market) => change({ market })} options={[all, ...(counts.market_names ?? []).map((item) => [item, item] as const)]} />
          <Select testId="results-timeframe" label="Candle length" value={filter.timeframe} onChange={(timeframe) => change({ timeframe })} options={[all, ...(counts.timeframe_names ?? []).map((item) => [item, item] as const)]} />
        </div>
        {problem ? <StateNotice tone="negative" title="Not done" role="alert">{problem}</StateNotice> : null}
        {page ? (
          <>
            <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
              <span data-testid="results-matched">{page.matched ? `Results ${formatCount(page.offset + 1)} to ${formatCount(page.offset + page.rows.length)} of ${formatCount(page.matched)}` : "No result matches these filters"}</span>
              <Button size="xs" disabled={!filter.offset} onClick={() => setFilter((now) => ({ ...now, offset: Math.max(0, now.offset - PAGE) }))}>Previous</Button>
              <Button size="xs" data-testid="results-next" disabled={page.offset + PAGE >= page.matched} onClick={() => setFilter((now) => ({ ...now, offset: now.offset + PAGE }))}>Next</Button>
              {finished ? null : <Button size="xs" onClick={() => setAgain((count) => count + 1)}>Read again</Button>}
            </div>
            <DataTable caption="Evaluated configurations" captionHidden testId="results-table">
              <thead><tr><th scope="col">Strategy</th><th scope="col">Market</th><th scope="col" className="text-right">Past return</th><th scope="col" className="text-right">Deepest fall</th><th scope="col" className="text-right">Sharpe</th><th scope="col" className="text-right">Trades</th><th scope="col">Fast screen</th>{tested ? <th scope="col">Luck test</th> : null}<th scope="col">Compare</th><th scope="col">Exact test</th></tr></thead>
              <tbody>{page.rows.map((row) => (
                <tr key={id(row)}>
                  <th scope="row" className="text-left"><span translate="no">{row.strategy}</span><span className="block text-xs font-normal text-fg-subtle" translate="no">{Object.entries(row.parameters).map(([name, value]) => `${name} ${value}`).join(", ")}</span></th>
                  <td className="whitespace-nowrap" translate="no">{row.market} {row.timeframe}</td>
                  <td className="num text-right"><Change fraction={share(row.net_return)} /></td>
                  <td className="num text-right">{formatShare(share(row.max_drawdown))}</td>
                  <td className="num text-right">{ratio(row.sharpe)}</td>
                  <td className="num text-right">{formatCount(row.trades)}</td>
                  <td>{row.outcome === "PASSED_SCREEN" ? "Passed" : <>Rejected<span className="block text-xs text-fg-subtle">{REJECTION_NAMES[row.rejections[0]] ?? row.rejections[0]}</span></>}</td>
                  {tested ? <td>{LUCK_NAMES[row.luck ?? "NOT_TESTED"]}{typeof row.luck_chance === "number" ? <span className="num block text-xs text-fg-subtle">{formatShare(share(row.luck_chance))}</span> : null}</td> : null}
                  <td><input type="checkbox" aria-label={`Compare ${row.strategy} ${row.market}`} data-testid="results-pick" checked={picked.some((item) => id(item) === id(row))}
                    disabled={picked.length >= 4 && !picked.some((item) => id(item) === id(row))}
                    onChange={(event) => setPicked(event.target.checked ? [...picked, row] : picked.filter((item) => id(item) !== id(row)))} /></td>
                  <td><Button size="xs" data-testid="results-exact" disabled={checking !== null} onClick={() => exact(row)}>{checking === id(row) ? "Testing" : "Show details"}</Button></td>
                </tr>))}</tbody>
            </DataTable>
          </>
        ) : <p className="ui m-0 text-sm text-fg-muted" role="status">Reading the results</p>}

        {picked.length > 1 ? (
          <DataTable caption="Side by side" testId="results-compare">
            <thead><tr><th scope="col">Figure</th>{picked.map((row) => <th key={id(row)} scope="col" translate="no">{row.strategy} {row.market}</th>)}</tr></thead>
            <tbody>{figures(picked[0]).map(([name], at) => (
              <tr key={name}><th scope="row">{name}</th>{picked.map((row) => <td key={id(row)} className="num">{figures(row)[at][1]}</td>)}</tr>))}</tbody>
          </DataTable>
        ) : null}

        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-fg-muted">Compare all results by</span>
          {([["family", "Signal"], ["market", "Market"], ["timeframe", "Candle length"], ["strategy", "Strategy"]] as const).map(([by, name]) => (
            <Button key={by} size="xs" data-testid={`compare-${by}`} onClick={() => compare(by)}>{name}</Button>))}
        </div>
        {groups ? (
          <DataTable caption="All results by group" captionHidden testId="results-groups">
            <thead><tr><th scope="col">Group</th><th scope="col" className="text-right">Evaluations</th><th scope="col" className="text-right">Passed</th><th scope="col" className="text-right">Middle return</th><th scope="col" className="text-right">Best return</th><th scope="col" className="text-right">Middle deepest fall</th></tr></thead>
            <tbody>{groups.groups.map((group) => (
              <tr key={group.group}>
                <th scope="row" translate="no">{group.group}</th>
                <td className="num text-right">{formatCount(group.evaluations)}</td>
                <td className="num text-right">{formatCount(group.passed_screen)}</td>
                <td className="num text-right"><Change fraction={share(group.median_net_return)} /></td>
                <td className="num text-right"><Change fraction={share(group.best_net_return)} /></td>
                <td className="num text-right">{formatShare(share(group.median_max_drawdown))}</td>
              </tr>))}</tbody>
          </DataTable>
        ) : null}

        {check ? <CheckDetail key={id(check.setting)} check={check} figures={figures(check.setting)} onClose={() => setCheck(null)} /> : null}
      </div>
    </Panel>
  );
}
