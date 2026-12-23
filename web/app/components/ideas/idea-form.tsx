"use client";

import React, { useState } from "react";
import { buildIdea, EMPTY_IDEA_FORM, END_REASONS, IDEA_FIELDS, ideaFormOf, ideaRefusal, type IdeaField, type IdeaForm, type IdeaRevision } from "../../lib/idea-log";
import { sendRevision } from "../revision-log";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { NumberField } from "../ui/number-field";
import { TextArea, TextField } from "../ui/text-field";

const GRID = "grid gap-4 sm:grid-cols-2 lg:grid-cols-3";
const RADIOS: readonly IdeaField[] = ["direction", "state", "end_reason", "acted"];

/** Records a new idea, or adds the next version of ``idea``. */
export function IdeaFormView({ idea, today, startEnded = false, onDone, onCancel }: {
  idea?: IdeaRevision; today: string; startEnded?: boolean; onDone: () => void; onCancel: () => void;
}) {
  const [form, setForm] = useState<IdeaForm>(() => (idea ? { ...ideaFormOf(idea), ...(startEnded ? { state: "CLOSED" } : {}) } : EMPTY_IDEA_FORM));
  const [problems, setProblems] = useState<Partial<Record<IdeaField, string>>>({});
  const [failure, setFailure] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const [key] = useState(() => globalThis.crypto.randomUUID());
  const set = (field: IdeaField) => (value: string) => {
    setForm((old) => ({ ...old, [field]: field === "currency" ? value.toUpperCase() : value }));
    setProblems((old) => ({ ...old, [field]: undefined }));
  };
  const number = (field: IdeaField) => ({ id: field, value: form[field], onChange: set(field), problems: problems[field] ? [problems[field]] : [] });
  const text = (field: IdeaField) => ({ id: field, value: form[field], onChange: set(field), problem: problems[field] });
  const why = (field: IdeaField) => (problems[field] ? <p className="ui m-0 mt-1 text-xs text-negative-fg">{problems[field]}</p> : null);
  const lastDay = form.expires_on && form.expires_on < today ? form.expires_on : today;
  const outcome = form.state === "CLOSED" ? (
    <fieldset className="ui m-0 flex min-w-0 flex-col gap-4 border-0 p-0" data-testid="idea-outcome">
      <legend className="mb-3 p-0 text-sm font-semibold text-fg">What happened</legend>
      <div className="max-w-2xl"><Choice name="end_reason" legend="Why did it end?" value={form.end_reason} onChange={set("end_reason")} options={END_REASONS} />{why("end_reason")}</div>
      <div className={GRID}>
        <TextField {...text("end_date")} label="Date of the last price" type="date" max={lastDay} hint="On or before the day the idea ends, also if you write it down later." />
        <NumberField {...number("end_price")} label="Last price" />
        {form.benchmark_name ? <NumberField {...number("benchmark_end")} label={`${form.benchmark_name} on that date`} hint="Leave empty if you do not know it." /> : null}
      </div>
      <div className="max-w-xl"><Choice name="acted" legend="Did you trade on it?" value={form.acted} onChange={set("acted")} options={[["YES", "Yes"], ["NO", "No"], ["", "Not answered"]] as const} /></div>
      <TextArea {...text("lesson")} label="What did you learn? (optional)" hint="Being right for the wrong reason is worth writing down too." />
    </fieldset>
  ) : null;
  return (
    <form data-testid="idea-form" aria-label={idea ? "Change this idea" : "Write down an idea"} className="flex flex-col gap-5" noValidate onSubmit={async (event) => {
      event.preventDefault(); setFailure(null);
      const built = buildIdea(form, today);
      if ("problems" in built) {
        setProblems(built.problems);
        const order = startEnded ? [...IDEA_FIELDS.slice(IDEA_FIELDS.indexOf("state")), ...IDEA_FIELDS] : IDEA_FIELDS;
        const first = order.find((field) => built.problems[field]);
        if (first) event.currentTarget.querySelector<HTMLElement>(RADIOS.includes(first) ? `input[name=${first}]` : `#${first}`)?.focus();
        return;
      }
      setBusy(true);
      const answer = await sendRevision("/api/personal-ideas", { action: idea ? "change" : "record", ...(idea ? { idea_id: idea.idea_id, expected_revision: idea.revision } : {}), ...built.payload, idempotency_key: key });
      setBusy(false);
      if (!answer.ok) { setFailure(ideaRefusal(answer.detail)); return; }
      onDone();
    }}>
      {startEnded ? <>{outcome}<h3 className="ui m-0 border-t border-line-subtle pt-5 text-sm font-semibold text-fg">Your idea</h3></> : null}
      <div className={GRID}>
        <TextField {...text("instrument_name")} label="What is it about?" maxLength={60} placeholder="AAPL" />
        <div><Choice name="direction" legend="What do you expect?" value={form.direction} onChange={set("direction")} options={[["UP", "Price rises"], ["DOWN", "Price falls"]] as const} />{why("direction")}</div>
        <TextField {...text("currency")} label="Currency" maxLength={3} placeholder="USD" />
        <TextField {...text("start_date")} label="Start date" type="date" max={today} />
        <NumberField {...number("start_price")} label="Start price" hint="Your idea is measured from here." />
        <TextField {...text("expires_on")} label="Decide by" type="date" hint="On this day you check whether you were right." />
      </div>
      <TextArea {...text("thesis")} label="What do you expect, and why?" hint="One or two sentences." />
      <TextArea {...text("evidence")} label="What is it based on?" hint="Name each source and its date, such as: annual report 2025, page 12, published 3 Feb 2026." />
      <TextArea {...text("risks")} label="What speaks against it?" hint="The best argument of somebody who disagrees." />
      <TextArea {...text("invalidation")} label="What would prove you wrong before then?" hint="Something you can check, such as: the margin falls below 20 % in the next report." />
      <div className={GRID}>
        <TextField {...text("benchmark_name")} label="Compare with (optional)" maxLength={60} placeholder="S&P 500" hint="In a rising market almost every idea looks right. A comparison shows it." />
        <NumberField {...number("benchmark_start")} label="Its value on the start date" />
      </div>
      {startEnded ? null : <div className="max-w-md"><Choice name="state" legend="Is there an outcome yet?" value={form.state} onChange={set("state")} options={[["OPEN", "Still running"], ["CLOSED", "It has ended"]] as const} /></div>}
      {startEnded ? null : outcome}
      {Object.values(problems).some(Boolean) ? <p role="alert" className="ui m-0 text-sm text-negative-fg" data-testid="idea-problems">Not saved. Check the marked fields.</p> : null}
      {failure ? <p role="alert" className="ui m-0 text-sm text-negative-fg" data-testid="idea-failure">Not saved. {failure}</p> : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={busy} data-testid="idea-save">{busy ? "Saving…" : idea ? "Save changes" : "Save idea"}</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
