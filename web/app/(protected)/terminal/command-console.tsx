"use client";

import React, { FormEvent, useId, useState } from "react";
import { reasonText } from "../../lib/research-reasons";
import { Button } from "../../components/ui/button";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { COMMANDS, commandInputs, type Field } from "./command-kinds";

export type CommandWindow = { label: string; family: string; dataset: string };
export type RunningCommand = { id: string; kind: string; requestedAt: string };

const INPUT = "ui h-9 w-full rounded-md border border-line bg-surface px-2.5 text-sm text-fg disabled:opacity-60";

function newKey(): string {
  return `terminal-${crypto.randomUUID()}`;
}

/** The label names the control and nothing else; the hint is its description. */
function Labelled({ label, hint, children }: { label: string; hint?: string; children: React.ReactElement<React.AriaAttributes & { id?: string }> }) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <label htmlFor={id} className="ui text-sm font-medium text-fg">{label}</label>
      {React.cloneElement(children, { id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint ? <span id={`${id}-hint`} className="text-xs text-fg-muted">{hint}</span> : null}
    </div>
  );
}

export function CommandConsole({ blocked, windows = [], running = [] }: { blocked: Record<string, string[]>; windows?: CommandWindow[]; running?: RunningCommand[] }) {
  const [kind, setKind] = useState("STRATEGY_SEARCH");
  const [values, setValues] = useState<Record<string, string>>({});
  const [key, setKey] = useState(newKey);
  const [result, setResult] = useState<string>();
  const [submitting, setSubmitting] = useState(false);
  const listId = useId();
  const command = COMMANDS[kind];
  const reasons = blocked[kind] ?? [];
  const usesWindow = command.fields.some((field) => field.source === "dataset");
  const startable = running.filter((item) => item.kind === command.stops);
  const window_ = windows.findIndex((item) => item.family === values.family && item.dataset === values.dataset_version_id);

  function choose(next: string) {
    setKind(next);
    setValues({});
    setKey(newKey());
    setResult(undefined);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting || reasons.length) return;
    setResult("Submitting…");
    setSubmitting(true);
    try {
      const response = await fetch("/api/terminal/commands", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, inputs: commandInputs(kind, values), idempotency_key: key }),
      });
      const body: unknown = await response.json().catch(() => ({}));
      const record = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
      const detail = record.detail;
      if (response.ok) {
        if (typeof record.command_id === "string" && record.command_id.length > 0
          && typeof record.state === "string" && record.state.length > 0) {
          setResult(`Recorded as ${record.command_id}, state ${record.state.toLowerCase()}. Reload the page to follow it below.`);
          setKey(newKey());
        } else {
          setResult("The outcome is unknown: the answer was incomplete. Check the recent commands before you try again. Trying again uses the same request key, so the command cannot run twice.");
        }
      } else if (detail && typeof detail === "object" && Array.isArray((detail as { reasons?: unknown }).reasons)) {
        setResult(`Blocked: ${(detail as { reasons: unknown[] }).reasons.map((reason) => reasonText(String(reason))).join(" ")}`);
      } else {
        setResult(`Refused (${response.status}): ${typeof detail === "string" ? reasonText(detail) : "the values are not valid."}`);
      }
    } catch {
      setResult("The outcome is unknown: the connection failed. Check the recent commands before you try again. Trying again uses the same request key, so the command cannot run twice.");
    } finally {
      setSubmitting(false);
    }
  }

  function control(field: Field) {
    const shared = {
      name: field.name, required: true, disabled: submitting, className: INPUT, value: values[field.name] ?? "",
      onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setValues((now) => ({ ...now, [field.name]: event.target.value })),
    };
    if (field.options) return <select {...shared}><option value="">Choose</option>{field.options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>;
    if (field.range) return <input {...shared} type="number" inputMode="numeric" min={field.range[0]} max={field.range[1]} step={1} />;
    return <input {...shared} type="text" autoComplete="off" spellCheck={false} list={field.source === "running" && startable.length ? `${listId}-running` : undefined} />;
  }

  return (
    <form onSubmit={submit} aria-label="Terminal command console" className="flex flex-col gap-4 rounded-md border border-line-subtle p-4">
      <Labelled label="Command" hint={command.text}>
        <select value={kind} disabled={submitting} onChange={(event) => choose(event.target.value)} className={`${INPUT} max-w-md`}>
          {Object.entries(COMMANDS).map(([value, item]) => <option key={value} value={value}>{item.label}</option>)}
        </select>
      </Labelled>
      {reasons.length ? (
        <StateNotice title="This command cannot start yet" tone="blocked" role="status">
          <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4">{reasons.map((reason) => <li key={reason} className="ui" title={reason}>{reasonText(reason)}</li>)}</ul>
        </StateNotice>
      ) : (
        <>
          {usesWindow && windows.length ? (
            <Labelled label="Take strategy and data from a study" hint="Optional. It fills the two fields below.">
              <select value={window_ < 0 ? "" : String(window_)} disabled={submitting} className={`${INPUT} max-w-md`}
                onChange={(event) => { const item = windows[Number(event.target.value)]; if (event.target.value && item) setValues((now) => ({ ...now, family: item.family, dataset_version_id: item.dataset })); }}>
                <option value="">Type them myself</option>
                {windows.map((item, index) => <option key={`${item.dataset}-${index}`} value={index}>{item.label}</option>)}
              </select>
            </Labelled>
          ) : null}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {command.fields.map((field) => (
              <Labelled key={field.name} label={field.label} hint={field.range ? `${field.range[0]} to ${field.range[1]}` : field.hint}>{control(field)}</Labelled>
            ))}
          </div>
          {startable.length ? <datalist id={`${listId}-running`}>{startable.map((item) => <option key={item.id} value={item.id}>{item.requestedAt}</option>)}</datalist> : null}
          <TechnicalDetails summary="Request key">
            <Labelled label="Request key" hint="The same key never runs a command twice.">
              <input disabled={submitting} value={key} onChange={(event) => setKey(event.target.value)} required className={INPUT} spellCheck={false} />
            </Labelled>
          </TechnicalDetails>
        </>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" disabled={submitting || reasons.length > 0}>{submitting ? "Submitting…" : "Queue command"}</Button>
        <p aria-live="polite" className="ui m-0 min-w-0 flex-1 basis-60 text-sm text-fg-muted">{result ?? ""}</p>
      </div>
    </form>
  );
}
