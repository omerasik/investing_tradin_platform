"use client";

import React, { useState } from "react";
import { cn } from "../../lib/cn";
import { buildRulesRequest, emptyRulesForm, NO_RULE, validateRulesTest, type RulesForm, type RulesTest } from "../../lib/evaluation-rules";
import { FTMO_PROGRAMS, FTMO_SOURCE, withFtmo } from "../../lib/ftmo-programs";
import { readCalculationAnswer, type CalculationAnswer, type RebalanceReason } from "../../lib/rebalance";
import { formOfSaved, withSaved, type Rulebook, type SavedRules } from "../../lib/saved-rules";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { inputClass, NumberField } from "../ui/number-field";
import { Panel, StateNotice } from "../ui/panel";
import { RulesResult } from "./rules-result";
import { SaveRules } from "./save-rules";

export type TestOption = { id: string; label: string; market: string; synthetic: boolean };
const YES_NO = [["YES", "Yes"], ["NO", "No"]] as const;
const RESTRICTIONS = [["", "Choose"], [NO_RULE, "No such rule"], ["NO_FILLS_IN_WINDOW", "No trades in that time"], ["NO_OPEN_POSITIONS_IN_WINDOW", "No open positions in that time"]] as const;
const ZONES = ["UTC", "America/New_York", "America/Chicago", "Europe/London", "Europe/Berlin", "Europe/Prague", "Europe/Istanbul", "Asia/Dubai"];

function Problems({ messages }: { messages: string[] }) {
  return messages.map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>);
}

function Pick({ id, label, value, options, onChange }: { id: string; label: string; value: string; options: readonly (readonly [string, string])[]; onChange: (value: string) => void }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-fg-muted">{label}</label>
      <select id={id} data-testid={id} className={cn(inputClass, "border-line font-sans")} value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map(([key, words]) => <option key={key} value={key}>{words}</option>)}
      </select>
    </div>
  );
}

/** The rules on the left, the ends of all accounts on the right. The result disappears as soon as one input changes. */
export function EvaluationRules({ tests, books: listed, chosen }: { tests: TestOption[]; books: Rulebook[] | null; chosen: string }) {
  const [form, setForm] = useState<RulesForm>(() => emptyRulesForm(chosen));
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<RulesTest> } | null>(null);
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState({ id: "", revision: 0 }); const [unusable, setUnusable] = useState(false);
  const [added, setAdded] = useState<{ listed: Rulebook[]; row: SavedRules } | null>(null);
  const books = listed && added?.listed === listed ? withSaved(listed, added.row) : listed;
  const [ftmo, setFtmo] = useState({ id: "", failed: false });
  const [note, setNote] = useState<string | null>(null);
  const [unsaved, setUnsaved] = useState<{ request: string; reasons: RebalanceReason[] } | null>(null);
  const request = JSON.stringify(buildRulesRequest(form));
  const answer = answered?.request === request ? answered.answer : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : unsaved?.request === request ? unsaved.reasons : [];
  const book = books?.find((item) => item.rulebook_id === picked.id);
  const test = tests.find((item) => item.id === form.test_id);
  const set = <K extends keyof RulesForm>(key: K, value: RulesForm[K]) => setForm((f) => ({ ...f, [key]: value }));
  const at = (field: string) => reasons.filter((r) => r.field === field).map((r) => r.message);
  type TextKey = { [K in keyof RulesForm]: string extends RulesForm[K] ? K : never }[keyof RulesForm];
  type YesKey = Exclude<keyof RulesForm, TextKey | "source">;
  const field = (key: TextKey, label: string, more: { unit?: string; hint?: string; placeholder?: string; numeric?: boolean; maxLength?: number } = {}, server: string = key) => (
    <NumberField id={key} label={label} value={form[key]} onChange={(value) => set(key, value)} problems={at(server)} {...more} />
  );
  const yesNo = (key: YesKey, legend: string, server: string) => (
    <div className="min-w-0"><Choice name={key} legend={legend} options={YES_NO} value={form[key]} onChange={(value) => set(key, value)} /><Problems messages={at(server)} /></div>
  );
  const select = (key: TextKey, label: string, options: readonly (readonly [string, string])[], server: string = key) => (
    <div className="min-w-0">
      <label htmlFor={key} className="mb-1 block text-xs font-medium text-fg-muted">{label}</label>
      <select id={key} data-testid={key} className={cn(inputClass, "font-sans", at(server).length ? "border-negative" : "border-line")} aria-invalid={at(server).length > 0} value={form[key]} onChange={(event) => set(key, event.target.value)}>
        {options.map(([value, words]) => <option key={value} value={value}>{words}</option>)}
      </select>
      <Problems messages={at(server)} />
    </div>
  );
  const open = "Do open gains and losses count?";
  const trailing = form.drawdown_kind !== "" && form.drawdown_kind !== "STATIC";

  const fill = (saved: SavedRules) => {
    const filled = formOfSaved(saved, form);
    setUnusable(!filled);
    setPicked({ id: saved.rulebook_id, revision: saved.revision });
    if (filled) setForm(filled);
  };
  const pick = (id: string, revision?: number) => {
    setNote(null);
    const versions = books?.find((item) => item.rulebook_id === id)?.versions;
    const saved = versions?.find((item) => item.revision === revision) ?? versions?.[0];
    if (saved) fill(saved); else { setPicked({ id: "", revision: 0 }); setUnusable(false); }
  };
  const fillFtmo = (id: string) => {
    if (!id) return;
    const next = withFtmo(form, id);
    setFtmo({ id: next ? id : "", failed: !next });
    if (next) { setForm(next); setPicked({ id: "", revision: 0 }); setUnusable(false); setNote(null); }
  };
  const filled = form.firm === "FTMO" ? FTMO_PROGRAMS.find((item) => item.id === ftmo.id) : undefined;
  const day = (saved: SavedRules) => saved.recorded_at.slice(0, 10);

  const run = async () => {
    setBusy(true);
    let next: CalculationAnswer<RulesTest>;
    try {
      const response = await fetch("/api/prop-firm", { method: "POST", headers: { "Content-Type": "application/json" }, body: request });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), (body) => validateRulesTest(body, { days: form.days.trim(), fictional: form.source === "FICTIONAL_FIXTURE" }));
      if (next.kind === "FAILED" && response.status >= 404 && response.status !== 422 && response.status !== 429) next = { kind: "FAILED", message: response.status === 404 ? "This test or its prices are no longer available. Reload the page." : "The test or its prices could not be read, so nothing was calculated." };
    } catch { next = { kind: "FAILED", message: "The calculation service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <div className="grid min-w-0 gap-5">
      <form className="grid min-w-0 gap-5" aria-label="Rules of the evaluation" onSubmit={(event) => { event.preventDefault(); if (!busy) void run(); }}>
        <Panel title="Strategy" description="The strategy, its costs and its prices are those of a test you saved.">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">{select("test_id", "Saved test", [["", "Choose"], ...tests.map((item) => [item.id, item.label] as const)])}</div>
            {field("days", "Trading days you would give it", { hint: "Every day is tried as the first day of a new account. If the firm has no time limit, type how long you would try." })}
          </div>
        </Panel>
        <Panel title="Where the rules come from">
          <div className="grid gap-4 sm:grid-cols-2">
            {books?.length ? <>
              <Pick id="saved_rules" label="Saved rules" value={book ? picked.id : ""} onChange={(id) => pick(id)} options={[["", "None, I type them"], ...books.map((item) => [item.rulebook_id, item.versions[0].name] as const)]} />
              {book && book.versions.length > 1 ? <Pick id="saved_version" label="Version" value={String(picked.revision)} onChange={(revision) => pick(picked.id, Number(revision))} options={book.versions.map((item, index) => [String(item.revision), `${item.revision}, saved ${day(item)}${index ? "" : " (latest)"}`] as const)} /> : null}
              {unusable ? <p role="alert" className="ui m-0 text-xs text-negative-fg sm:col-span-2">This page cannot show these saved rules exactly, so nothing was filled in.</p> : null}
            </> : null}
            <Pick id="ftmo_program" label="Fill in the rules of FTMO" value="" onChange={fillFtmo} options={[["", ftmo.id && form.firm === "FTMO" ? "Filled in, choose another" : "Choose a program"], ...FTMO_PROGRAMS.map((item) => [item.id, item.name] as const)]} />
            <div className="ui grid content-end gap-1 text-xs text-fg-muted" data-testid="ftmo-note">
              {ftmo.failed ? <p role="alert" className="m-0 text-negative-fg">Type the size of the account first. FTMO states its limits as parts of it.</p>
                : filled ? <p className="m-0">{filled.name}, as FTMO&apos;s page stated it on {FTMO_SOURCE.read_on}. {filled.note} Compare it with <a href={FTMO_SOURCE.document_url} target="_blank" rel="noopener noreferrer">the page</a> before you rely on it, and answer the question about leverage yourself.</p>
                  : <p className="m-0">Needs the size of the account below. You can change every answer.</p>}
            </div>
            <div className="min-w-0 sm:col-span-2">
              <Choice name="source" legend="These rules are" options={[["FIRM_PUBLISHED_DOCUMENT", "From a firm's document"], ["FICTIONAL_FIXTURE", "Made up, to try things"]] as const} value={form.source} onChange={(value) => set("source", value)} />
              <Problems messages={at("source.kind")} />
            </div>
            {form.source === "FIRM_PUBLISHED_DOCUMENT" ? <>
              {field("firm", "Firm", { numeric: false, maxLength: 120 }, "source.firm")}
              {field("program", "Program", { numeric: false, maxLength: 120, hint: "Name and account size, as the firm writes them." }, "source.program")}
              <div className="min-w-0 sm:col-span-2">
                <label htmlFor="document_url" className="mb-1 block text-xs font-medium text-fg-muted">Address of the document</label>
                <input id="document_url" data-testid="document_url" type="url" maxLength={500} autoComplete="off" className={cn(inputClass, "font-sans", at("source.document_url").length ? "border-negative" : "border-line")} aria-invalid={at("source.document_url").length > 0} value={form.document_url} onChange={(event) => set("document_url", event.target.value)} />
                <Problems messages={at("source.document_url")} />
              </div>
              {field("document_version", "Its version or date", { numeric: false, maxLength: 120 }, "source.document_version")}
              <div className="min-w-0">
                <label htmlFor="retrieved_on" className="mb-1 block text-xs font-medium text-fg-muted">Day you read it</label>
                <input id="retrieved_on" data-testid="retrieved_on" type="date" className={cn(inputClass, at("source.retrieved_on").length ? "border-negative" : "border-line")} aria-invalid={at("source.retrieved_on").length > 0} value={form.retrieved_on} onChange={(event) => set("retrieved_on", event.target.value)} />
                <Problems messages={at("source.retrieved_on")} />
              </div>
            </> : null}
          </div>
        </Panel>
        <Panel title="Account and trading day" description="Type amounts of money, not percentages. Amounts are rounded to cents.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("initial_balance", "Size of the account")}
            {field("currency", "Currency", { numeric: false, placeholder: "USD" })}
            {field("daily_reset_local_time", "A new trading day begins at", { numeric: false, placeholder: "17:00" })}
            <div className="min-w-0">
              <label htmlFor="time_zone" className="mb-1 block text-xs font-medium text-fg-muted">In the time zone</label>
              <input id="time_zone" data-testid="time_zone" list="time-zones" maxLength={64} autoComplete="off" spellCheck={false} placeholder="America/New_York" className={cn(inputClass, "font-sans", at("time_zone").length ? "border-negative" : "border-line")} aria-invalid={at("time_zone").length > 0} value={form.time_zone} onChange={(event) => set("time_zone", event.target.value)} />
              <datalist id="time-zones">{ZONES.map((zone) => <option key={zone} value={zone} />)}</datalist>
              <Problems messages={at("time_zone")} />
            </div>
          </div>
        </Panel>
        <Panel title="Loss limits">
          <div className="grid gap-4 sm:grid-cols-2">
            {yesNo("has_daily_loss", "Is there a daily loss limit?", "daily_loss")}
            {form.has_daily_loss === "YES" ? <>
              {field("daily_loss_amount", "Daily loss limit", { unit: "money" }, "daily_loss.amount")}
              {select("daily_loss_reference", "Counted from", [["", "Choose"], ["START_OF_DAY_BALANCE", "Balance at the start of the day"], ["START_OF_DAY_MAX_BALANCE_EQUITY", "Balance or account value then, the higher"]], "daily_loss.reference")}
              {yesNo("daily_loss_open", open, "daily_loss.measured_on")}
            </> : null}
            <div className="hidden sm:col-span-2 sm:block" />
            {yesNo("has_drawdown", "Is there a total loss limit?", "maximum_drawdown")}
            {form.has_drawdown === "YES" ? <>
              {field("drawdown_amount", "Total loss limit", { unit: "money" }, "maximum_drawdown.amount")}
              {select("drawdown_kind", "Counted from", [["", "Choose"], ["STATIC", "Starting balance, never moves"], ["TRAILING_END_OF_DAY", "Highest value at the end of a day"], ["TRAILING_INTRADAY", "Highest value at any moment"]], "maximum_drawdown.kind")}
              {yesNo("drawdown_open", open, "maximum_drawdown.measured_on")}
              {trailing ? <>{yesNo("peak_open", "Do open gains raise the limit?", "maximum_drawdown.peak_basis")}{yesNo("drawdown_lock", "Does it stop at the starting balance?", "maximum_drawdown.lock")}</> : null}
            </> : null}
            <div className="hidden sm:col-span-2 sm:block" />
            {yesNo("touching", "Is a limit broken when it is only touched?", "limit_comparison")}
          </div>
        </Panel>
        <Panel title="Target and other rules">
          <div className="grid gap-4 sm:grid-cols-2">
            {yesNo("has_target", "Is there a profit target?", "profit_target")}
            {form.has_target === "YES" ? <>{field("target_amount", "Profit target", { unit: "money" }, "profit_target.amount")}{yesNo("target_open", open, "profit_target.measured_on")}</> : null}
            {yesNo("has_best_day", "Is the share of the best day limited?", "best_day_share_percent")}
            {form.has_best_day === "YES" ? field("best_day_share_percent", "At most this part of the profit", { unit: "%", hint: "Often called consistency. Too much on one day breaks nothing, but the account must go on." }) : null}
            {yesNo("has_minimum_days", "Is there a minimum number of trading days?", "minimum_trading_days")}
            {form.has_minimum_days === "YES" ? field("minimum_trading_days", "Minimum trading days", { hint: "Days with at least one trade." }) : null}
            {yesNo("has_leverage", "Is there a highest leverage?", "maximum_leverage")}
            {form.has_leverage === "YES" ? field("maximum_leverage", "Highest leverage", { hint: "30 for 1:30." }) : null}
            {yesNo("has_markets", "Are only some markets allowed?", "allowed_instruments")}
            {form.has_markets === "YES" ? field("allowed_instruments", "Allowed markets", { numeric: false, maxLength: 2_000, hint: `Separated by commas${test ? `. This test uses ${test.market}` : ""}.` }) : null}
            {select("news", "Trading around news", RESTRICTIONS, "news_event_restriction")}
            {select("weekend", "Trading on weekends", RESTRICTIONS, "weekend_restriction")}
          </div>
          <Button type="submit" variant="primary" size="md" className="mt-4" disabled={busy} data-testid="run-rules">{busy ? "Calculating…" : "Try every first day"}</Button>
        </Panel>
      </form>
      {books ? <SaveRules key={book?.rulebook_id ?? "new"} form={form} book={book} note={note} onSaved={(saved, words) => { if (listed) setAdded({ listed, row: saved }); setNote(words); fill(saved); }} onRefused={(found) => { setAnswered(null); setUnsaved({ request, reasons: found }); }} /> : null}
      </div>

      <Panel title="Result" className="min-w-0 xl:sticky xl:top-4" bodyClassName="p-0" aria-live="polite" aria-busy={busy}>
        {answer?.kind === "RESULT" ? <RulesResult test={answer.value} synthetic={test?.synthetic ?? false} />
          : <div className="p-4">
            {answer?.kind === "REFUSED" ? (
              <StateNotice tone="warning" title="This cannot be calculated yet" role="alert">
                <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4" data-testid="rules-refused">{[...new Set(reasons.map((r) => r.message))].map((message) => <li key={message}>{message}</li>)}</ul>
              </StateNotice>
            ) : answer?.kind === "FAILED" ? <StateNotice tone="negative" title="No result" role="alert">{answer.message}</StateNotice>
              : <p className="ui m-0 text-sm text-fg-muted">{answered ? "You changed something. Calculate again to see the new result." : "Choose a saved test, answer every question from the firm's document, then calculate. You see how often a new account would have reached the target or broken a limit."}</p>}
          </div>}
      </Panel>
    </div>
  );
}
