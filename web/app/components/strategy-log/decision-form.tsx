"use client";

import React, { useState } from "react";
import { decisionBody, decisionProblems, logRefusal, VERDICTS, type DecisionForm } from "../../lib/strategy-log";
import { sendRevision } from "../revision-log";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { TextArea, TextField } from "../ui/text-field";

/** Name, decision, reason and next question of a test: sent with ``payload``, which says whether it is new or a change. */
export function DecisionFormView({ start, payload, label, submit, onDone, onCancel }: {
  start: DecisionForm; payload: Record<string, unknown>; label: string; submit: string; onDone: () => void; onCancel: () => void;
}) {
  const [form, setForm] = useState(start); const [problems, setProblems] = useState<ReturnType<typeof decisionProblems>>({});
  const [failure, setFailure] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const [key] = useState(() => globalThis.crypto.randomUUID());
  const set = (field: keyof DecisionForm) => (value: string) => { setForm((old) => ({ ...old, [field]: value })); setProblems({}); };
  return (
    <form className="flex flex-col gap-4" aria-label={label} noValidate data-testid="decision-form" onSubmit={async (event) => {
      event.preventDefault();
      if (busy) return;
      setFailure(null);
      const missing = decisionProblems(form);
      setProblems(missing);
      const first = (["name", "verdict", "reason"] as const).find((field) => missing[field]);
      if (first) { event.currentTarget.querySelector<HTMLElement>(first === "verdict" ? "input[name=verdict]" : `#test_${first}`)?.focus(); return; }
      setBusy(true);
      const answer = await sendRevision("/api/strategy-log", { ...payload, ...decisionBody(form), idempotency_key: key });
      setBusy(false);
      if (!answer.ok) return setFailure(logRefusal(answer.detail));
      onDone();
    }}>
      <TextField id="test_name" label="Name" maxLength={80} value={form.name} problem={problems.name} onChange={set("name")} />
      <div><Choice name="verdict" legend="Your decision" options={VERDICTS} value={form.verdict} onChange={set("verdict")} />{problems.verdict ? <p className="ui m-0 mt-1 text-xs text-negative-fg">{problems.verdict}</p> : null}</div>
      <TextArea id="test_reason" label="Why?" hint="Needed with a decision. For example: the gain comes from two trades." value={form.reason} problem={problems.reason} onChange={set("reason")} />
      <TextArea id="test_next" label="What to ask next (optional)" hint="A question for a later test, not a change to this one." value={form.next_question} onChange={set("next_question")} />
      {failure ? <p role="alert" className="ui m-0 text-sm text-negative-fg">Not saved. {failure}</p> : null}
      <div className="flex flex-wrap gap-2"><Button type="submit" variant="primary" disabled={busy} data-testid="decision-save">{busy ? "Saving…" : submit}</Button><Button onClick={onCancel}>Cancel</Button></div>
    </form>
  );
}
