"use client";

import React, { useId, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CLASS_LABELS, IMPORT_PROBLEMS, VERDICT_LABELS, compareRows, figure, percent, postJson, resultHref, share,
  type ResultList, type SortKey,
} from "../../lib/research-results";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { inputClass } from "../ui/number-field";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { cn } from "../../lib/cn";

const SORTS: [SortKey, string][] = [["net_return", "Total return"], ["yearly_return", "Yearly return"], ["max_drawdown", "Deepest fall"], ["sharpe", "Sharpe ratio"], ["win_rate", "Win rate"], ["trades", "Trades"], ["name", "Name"]];
const Missing = () => <span className="text-fg-subtle">Not recorded</span>;

function ImportResults() {
  const router = useRouter(); const input = useRef<HTMLInputElement>(null); const problemId = useId();
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<{ good: boolean; text: string } | null>(null);
  async function send(file: File | undefined) {
    if (!file) return;
    setBusy(true); setAnswer(null);
    const sent = await postJson(`/api/research-results/import?${new URLSearchParams({ name: file.name })}`, file, "application/octet-stream");
    setBusy(false);
    if (input.current) input.current.value = "";
    if (!sent.ok) { setAnswer({ good: false, text: IMPORT_PROBLEMS[sent.code] ?? (sent.message || "The file was not stored.") }); return; }
    const left = (sent.value.left_out as unknown[] | undefined)?.length ?? 0;
    setAnswer({ good: true, text: `Stored: ${Number(sent.value.kept)}. Already there: ${Number(sent.value.already)}. Left out: ${left}.` });
    router.refresh();
  }
  return (
    <div className="grid justify-items-start gap-2">
      <input ref={input} type="file" accept=".json,.jsonl,.zip" className="sr-only" tabIndex={-1} aria-label="Report or archive file" aria-describedby={answer ? problemId : undefined} disabled={busy} onChange={(event) => void send(event.target.files?.[0])} data-testid="result-file" />
      <Button variant="primary" disabled={busy} onClick={() => input.current?.click()} data-testid="import-results">{busy ? "Checking the file" : "Import research files"}</Button>
      {answer ? <p id={problemId} role={answer.good ? "status" : "alert"} className={cn("ui m-0 max-w-[60ch] text-sm", answer.good ? "text-fg-muted" : "text-negative-fg")} data-testid="import-answer">{answer.text}</p> : null}
    </div>
  );
}

export function ResultsList({ list }: { list: ResultList }) {
  const [words, setWords] = useState("");
  const [cls, setCls] = useState("");
  const [sort, setSort] = useState<SortKey>("net_return");
  const [ascending, setAscending] = useState(false);
  const classes = [...new Set(list.results.flatMap((result) => result.classes))];
  const rows = compareRows(list.results, words, cls, sort, ascending);
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted">These are research records. Comparing them changes nothing about what each one is: a rejected strategy stays rejected, and no result here is independently validated.</p>
        <ImportResults />
      </div>
      {list.results.length === 0 ? (
        <Panel title="No results yet"><p className="ui m-0 max-w-[70ch] text-sm text-fg-muted">Import a report or an archive of reports, or run a history test. Each file is checked before it is stored.</p></Panel>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-4">
            <label className="ui text-xs font-medium text-fg-muted sm:col-span-2">Search
              <input type="search" value={words} onChange={(event) => setWords(event.target.value)} className={cn(inputClass, "mt-1 border-line font-sans")} data-testid="results-search" />
            </label>
            <label className="ui text-xs font-medium text-fg-muted">Kind of evidence
              <select value={cls} onChange={(event) => setCls(event.target.value)} className={cn(inputClass, "mt-1 border-line font-sans")} data-testid="results-class">
                <option value="">All</option>
                {classes.map((item) => <option key={item} value={item}>{CLASS_LABELS[item] ?? item}</option>)}
              </select>
            </label>
            <label className="ui text-xs font-medium text-fg-muted">Sort by
              <span className="mt-1 flex gap-1">
                <select value={sort} onChange={(event) => setSort(event.target.value as SortKey)} className={cn(inputClass, "border-line font-sans")} data-testid="results-sort">
                  {SORTS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
                <Button onClick={() => setAscending(!ascending)} aria-pressed={ascending} data-testid="results-direction">{ascending ? "Low first" : "High first"}</Button>
              </span>
            </label>
          </div>
          <Panel title="Strategies side by side" description={`${rows.length} ${rows.length === 1 ? "row" : "rows"}`} bodyClassName="p-0">
            <DataTable caption="Strategies side by side" captionHidden testId="comparison" className="mb-0 rounded-none border-0">
              <thead><tr><th scope="col">Strategy</th><th scope="col">What it is</th><th scope="col">Markets and time</th><th scope="col">Verdict</th><th scope="col" className="!text-right">Total return</th><th scope="col" className="!text-right">Yearly return</th><th scope="col" className="!text-right">Deepest fall</th><th scope="col" className="!text-right">Sharpe ratio</th><th scope="col" className="!text-right">Win rate</th><th scope="col" className="!text-right">Trades</th></tr></thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.result.id}:${row.key}`} data-testid="comparison-row">
                    <th scope="row" className="whitespace-normal"><Link href={resultHref(row.result.id, row.key)} className="font-semibold">{row.name}</Link><span className="block text-2xs font-normal text-fg-muted">{row.result.title}</span></th>
                    <td className="whitespace-normal text-2xs">{row.result.classes.map((item) => <span key={item} className="mr-1 inline-block">{CLASS_LABELS[item] ?? item}</span>)}</td>
                    <td className="whitespace-normal">{row.asset ?? <Missing />}<span className="block text-2xs text-fg-muted">{row.from && row.to ? <span translate="no">{row.from} – {row.to}</span> : <Missing />}{row.timeframe ? <span translate="no"> · {row.timeframe}</span> : null}</span></td>
                    <td className="whitespace-normal">{row.verdict ? VERDICT_LABELS[row.verdict] ?? row.verdict : <Missing />}</td>
                    <td className="num text-right">{percent(row.metrics.net_return) ?? <Missing />}</td>
                    <td className="num text-right">{percent(row.metrics.yearly_return) ?? <Missing />}{row.yearly_is_calculated ? <span className="sr-only">calculated here</span> : null}{row.yearly_is_calculated ? <span aria-hidden="true">*</span> : null}</td>
                    <td className="num text-right">{share(row.metrics.max_drawdown) ?? <Missing />}</td>
                    <td className="num text-right">{figure(row.metrics.sharpe) ?? <Missing />}</td>
                    <td className="num text-right">{share(row.metrics.win_rate) ?? <Missing />}</td>
                    <td className="num text-right">{row.metrics.trades ?? <Missing />}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          </Panel>
          {list.results.some((result) => result.strategies.length === 0) ? (
            <Panel title="Results without strategies" bodyClassName="p-4">
              <ul className="ui m-0 grid gap-1 pl-4 text-sm">
                {list.results.filter((result) => result.strategies.length === 0).map((result) => <li key={result.id}><Link href={resultHref(result.id)}>{result.title}</Link></li>)}
              </ul>
            </Panel>
          ) : null}
          <p className="ui m-0 text-xs text-fg-muted">* Calculated here from the total return and the days it covers.</p>
        </>
      )}
      {list.problems.length ? (
        <StateNotice tone="negative" title="Some stored files could not be read" role="status">
          <ul className="ui m-0 pl-4" data-testid="result-problems">{list.problems.map((item) => <li key={`${item.name}:${item.reason}`}><span translate="no">{item.name}</span>: {IMPORT_PROBLEMS[item.reason] ?? item.reason}</li>)}</ul>
        </StateNotice>
      ) : null}
      {list.unavailable.length ? (
        <TechnicalDetails summary="Research that is known to exist and is not here">
          <ul className="ui m-0 grid gap-2 pl-4">{list.unavailable.map((item) => <li key={item.name}><strong>{item.name}</strong><span className="block">{item.note}</span></li>)}</ul>
        </TechnicalDetails>
      ) : null}
    </div>
  );
}
