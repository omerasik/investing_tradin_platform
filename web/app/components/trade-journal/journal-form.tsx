"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { cn } from "../../lib/cn";
import { buildTrade, EMPTY_JOURNAL_FORM, formOf, journalRefusal, type JournalField, type JournalForm, type JournalRevision, type PlannedTrade } from "../../lib/trade-journal";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { inputClass, NumberField } from "../ui/number-field";

async function send(body: Record<string, unknown>): Promise<{ ok: true; tradeId: string } | { ok: false; message: string }> {
  try {
    const response = await fetch("/api/personal-trade-journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const json = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    return response.ok ? { ok: true, tradeId: String(json.trade_id) } : { ok: false, message: journalRefusal(json.detail) };
  } catch { return { ok: false, message: "The journal did not answer, so it is not known whether this was saved. Save again: the same entry is never stored twice." }; }
}

function TextField({ id, label, hint, value, maxLength, type = "text", max, placeholder, list, problem, onChange }: {
  id: string; label: string; hint?: string; value: string; maxLength?: number; type?: "text" | "date"; max?: string; placeholder?: string; list?: readonly string[]; problem?: string;
  onChange: (value: string) => void;
}) {
  const described = [hint ? `${id}-hint` : null, problem ? `${id}-problem` : null].filter(Boolean).join(" ");
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-fg-muted">{label}</label>
      <input id={id} data-testid={id} type={type} value={value} max={max} maxLength={maxLength} placeholder={placeholder} autoComplete="off" list={list?.length ? `${id}-list` : undefined}
        className={cn(inputClass, "font-sans", problem ? "border-negative" : "border-line")} aria-invalid={Boolean(problem)} aria-describedby={described || undefined} onChange={(event) => onChange(event.target.value)} />
      {list?.length ? <datalist id={`${id}-list`}>{list.map((item) => <option key={item} value={item} />)}</datalist> : null}
      {hint ? <p id={`${id}-hint`} className="ui m-0 mt-1 text-2xs text-fg-subtle">{hint}</p> : null}
      {problem ? <p id={`${id}-problem`} className="ui m-0 mt-1 text-xs text-negative-fg">{problem}</p> : null}
    </div>
  );
}

function TextArea({ id, label, hint, value, problem, onChange }: { id: string; label: string; hint: string; value: string; problem?: string; onChange: (value: string) => void }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-fg-muted">{label}</label>
      <textarea id={id} data-testid={id} rows={3} maxLength={1000} value={value} aria-invalid={Boolean(problem)} aria-describedby={`${id}-hint${problem ? ` ${id}-problem` : ""}`} onChange={(event) => onChange(event.target.value)}
        className={cn("ui w-full resize-y rounded-md border bg-surface-inset px-2 py-1.5 text-sm text-fg", problem ? "border-negative" : "border-line")} />
      <p id={`${id}-hint`} className="ui m-0 mt-1 text-2xs text-fg-subtle">{hint}</p>
      {problem ? <p id={`${id}-problem`} className="ui m-0 mt-1 text-xs text-negative-fg">{problem}</p> : null}
    </div>
  );
}

const GRID = "grid gap-4 sm:grid-cols-2 lg:grid-cols-3";

/** Records a new trade, or adds the next version of ``trade``. It writes down what happened and places no order. */
export function JournalFormView({ trade, planned, setups, today, startClosed = false, onDone, onCancel }: {
  trade?: JournalRevision; planned?: PlannedTrade | null; setups: readonly string[]; today: string; startClosed?: boolean; onDone: (tradeId: string) => void; onCancel: () => void;
}) {
  const [form, setForm] = useState<JournalForm>(() => (trade ? { ...formOf(trade), ...(startClosed ? { state: "CLOSED" } : {}) } : { ...EMPTY_JOURNAL_FORM, ...planned }));
  const [problems, setProblems] = useState<Partial<Record<JournalField, string>>>({});
  const [failure, setFailure] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(() => globalThis.crypto.randomUUID());
  const set = (field: JournalField) => (value: string) => {
    setForm((old) => ({ ...old, [field]: field === "currency" ? value.toUpperCase() : value }));
    // The answer to a pending problem changes with the value; the next save checks everything again.
    setProblems((old) => ({ ...old, [field]: undefined, ...(field === "direction" || field === "entry_price" ? { stop_price: undefined } : {}) }));
  };
  const number = (field: JournalField) => ({ id: field, value: form[field], onChange: set(field), problems: problems[field] ? [problems[field]] : [] });
  const text = (field: JournalField) => ({ id: field, value: form[field], onChange: set(field), problem: problems[field] });
  return (
    <form data-testid="journal-form" aria-label={trade ? "Change this trade" : "Record a trade"} className="flex flex-col gap-5" noValidate onSubmit={async (event) => {
      event.preventDefault(); setFailure(null);
      const built = buildTrade(form, today);
      if ("problems" in built) {
        setProblems(built.problems);
        const first = Object.keys(EMPTY_JOURNAL_FORM).find((field) => built.problems[field as JournalField]);
        const target = first === "direction" ? "input[name=direction]" : `#${first}`;
        event.currentTarget.querySelector<HTMLElement>(target)?.focus();
        return;
      }
      setBusy(true);
      const answer = await send({ action: trade ? "change" : "record", ...(trade ? { trade_id: trade.trade_id, expected_revision: trade.revision } : {}), ...built.payload, idempotency_key: key });
      setBusy(false);
      if (!answer.ok) { setFailure(answer.message); return; }
      setKey(globalThis.crypto.randomUUID());
      onDone(answer.tradeId);
    }}>
      <div className={GRID}>
        <TextField {...text("instrument_name")} label="What you traded" maxLength={60} placeholder="AAPL" />
        <div>
          <Choice name="direction" legend="Direction" value={form.direction} onChange={set("direction")} options={[["LONG", "Bought first"], ["SHORT", "Sold first"]] as const} />
          {problems.direction ? <p className="ui m-0 mt-1 text-xs text-negative-fg">{problems.direction}</p> : null}
        </div>
        <TextField {...text("currency")} label="Currency" maxLength={3} placeholder="USD" />
        <NumberField {...number("quantity")} label="Quantity" hint="Units the price is for. For a contract: number of contracts times its multiplier." />
        <TextField {...text("entry_date")} label="Entry date" type="date" max={today} />
        <NumberField {...number("entry_price")} label="Entry price" hint="Bought in parts? Use the average price." />
        <NumberField {...number("stop_price")} label="Stop price when you entered" hint="Leave empty if you had none. It shows how much you risked." />
        <TextField {...text("setup")} label="Setup (optional)" maxLength={60} placeholder="Breakout" list={setups} hint="Your own name for this kind of trade. Results are compared by it." />
      </div>
      <TextArea {...text("reason")} label="Why did you enter?" hint="Your plan at the time, in your own words." />
      <div className="max-w-md"><Choice name="state" legend="Is the trade over?" value={form.state} onChange={set("state")} options={[["OPEN", "Still open"], ["CLOSED", "Closed"]] as const} /></div>
      {form.state === "CLOSED" ? (
        <>
          <div className={GRID}>
            <TextField {...text("exit_date")} label="Exit date" type="date" max={today} />
            <NumberField {...number("exit_price")} label="Exit price" hint="Sold in parts? Use the average price." />
            <NumberField {...number("fees")} label="All fees of this trade" hint="Entry and exit together. Type 0 if there were none." />
          </div>
          <div className="max-w-xl"><Choice name="followed_plan" legend="Did you follow your plan?" value={form.followed_plan} onChange={set("followed_plan")} options={[["YES", "Yes"], ["NO", "No"], ["", "Not answered"]] as const} /></div>
          <TextArea {...text("lesson")} label="What did you learn? (optional)" hint="What you would do again, and what you would not." />
        </>
      ) : null}
      {Object.values(problems).some(Boolean) ? <p role="alert" className="ui m-0 text-sm text-negative-fg" data-testid="journal-problems">Not saved. Check the marked fields.</p> : null}
      {failure ? <p role="alert" className="ui m-0 text-sm text-negative-fg" data-testid="journal-failure">Not saved. {failure}</p> : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={busy} data-testid="journal-save">{busy ? "Saving…" : trade ? "Save changes" : "Save trade"}</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

/** Take a trade out of the journal. Its versions stay readable. */
export function RemoveTrade({ trade, onCancel }: { trade: JournalRevision; onCancel: () => void }) {
  const router = useRouter();
  const [reason, setReason] = useState(""); const [problem, setProblem] = useState<string>(); const [busy, setBusy] = useState(false);
  const [key] = useState(() => globalThis.crypto.randomUUID());
  return (
    <form className="flex flex-col gap-3" aria-label="Remove this trade" noValidate onSubmit={async (event) => {
      event.preventDefault();
      if (!reason.trim()) return setProblem("Enter a reason.");
      setBusy(true);
      const answer = await send({ action: "remove", trade_id: trade.trade_id, expected_revision: trade.revision, reason: reason.trim(), idempotency_key: key });
      setBusy(false);
      if (!answer.ok) return setProblem(`Not removed. ${answer.message}`);
      router.push("/trade-journal"); router.refresh();
    }}>
      <p className="ui m-0 text-sm text-fg-muted">The trade disappears from your list and your figures. Its history stays stored. Removing it cannot be undone. Remove a trade only if it never happened or was entered twice, not because it lost money.</p>
      <div className="max-w-md"><TextField id="void_reason" label="Why?" maxLength={200} value={reason} problem={problem} onChange={(value) => { setReason(value); setProblem(undefined); }} /></div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={busy} data-testid="journal-remove">{busy ? "Removing…" : "Remove trade"}</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
