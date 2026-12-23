"use client";

import React from "react";
import { Plus, X } from "lucide-react";
import { cn } from "../../lib/cn";
import { COMPARISONS, EMPTY_CONDITION, SIGNALS, signalOf, type Condition, type RuleForm, type Side } from "../../lib/strategy-builder";
import { Button } from "../ui/button";
import { inputClass } from "../ui/number-field";

const field = cn(inputClass, "border-line font-sans");

function SideEditor({ id, name, side, numbers, onChange }: { id: string; name: string; side: Side; numbers: boolean; onChange: (side: Side) => void }) {
  const lengths = side.what === "number" ? ["number"] : signalOf(side.what)?.lengths ?? [];
  const labels: Record<string, string> = { number: "number", length: "candles", long_length: "longer time in candles" };
  return (
    <div className="flex min-w-0 flex-1 basis-64 gap-2">
      <select data-testid={id} aria-label={`${name}: what to look at`} className={cn(field, "flex-1")} value={side.what}
        onChange={(event) => onChange({ what: event.target.value, first: "", second: "" })}>
        {numbers ? <option value="number">A number</option> : null}
        {Object.entries(SIGNALS).map(([key, signal]) => <option key={key} value={key}>{signal.label}</option>)}
      </select>
      {lengths.map((key, i) => (
        <input key={key} data-testid={`${id}-${key}`} type="text" inputMode="decimal" autoComplete="off" maxLength={80} aria-label={`${name}: ${labels[key]}`} placeholder={key === "number" ? "number" : "candles"}
          className={cn(inputClass, "w-24 shrink-0 border-line")} value={i === 0 ? side.first : side.second}
          onChange={(event) => onChange(i === 0 ? { ...side, first: event.target.value } : { ...side, second: event.target.value })} />
      ))}
    </div>
  );
}

/** One rule: its conditions, and whether all or one of them must be true. */
export function RuleEditor({ id, title, rule, problems, onChange }: {
  id: string; title: string; rule: RuleForm; problems: string[]; onChange: (rule: RuleForm) => void;
}) {
  const set = (index: number, change: Partial<Condition>) => onChange({ ...rule, conditions: rule.conditions.map((item, i) => (i === index ? { ...item, ...change } : item)) });
  return (
    <fieldset className="ui m-0 min-w-0 border-0 p-0" data-testid={id}>
      <legend className="mb-2 p-0 text-sm font-semibold text-fg">{title}</legend>
      <div className="grid gap-3">
        {rule.conditions.length === 0 ? <p className="ui m-0 text-sm text-fg-muted">No condition. Add one, or leave this empty and close with an exit below.</p> : null}
        {rule.conditions.map((condition, index) => {
          const name = `${title}, condition ${index + 1}`;
          return (
            <div key={index} className="grid gap-2">
              {index > 0 ? (
                <select aria-label={`${title}: how conditions belong together`} className={cn(field, "w-auto justify-self-start")} value={rule.join}
                  onChange={(event) => onChange({ ...rule, join: event.target.value === "any" ? "any" : "all" })}>
                  <option value="all">and</option><option value="any">or</option>
                </select>
              ) : null}
              <div className="flex flex-wrap items-center gap-2">
                <SideEditor id={`${id}-${index}-left`} name={`${name}, left side`} side={condition.left} numbers={false} onChange={(left) => set(index, { left })} />
                <select data-testid={`${id}-${index}-op`} aria-label={`${name}: comparison`} className={cn(field, "w-32 shrink-0")} value={condition.op} onChange={(event) => set(index, { op: event.target.value })}>
                  {COMPARISONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
                <SideEditor id={`${id}-${index}-right`} name={`${name}, right side`} side={condition.right} numbers onChange={(right) => set(index, { right })} />
                <Button variant="ghost" size="icon" aria-label={`Remove ${name.toLowerCase()}`} onClick={() => onChange({ ...rule, conditions: rule.conditions.filter((_, i) => i !== index) })}><X aria-hidden="true" /></Button>
              </div>
            </div>
          );
        })}
        <Button className="justify-self-start" size="xs" data-testid={`${id}-add`} onClick={() => onChange({ ...rule, conditions: [...rule.conditions, EMPTY_CONDITION] })}><Plus aria-hidden="true" />Add a condition</Button>
        {problems.map((message) => <p key={message} className="ui m-0 text-xs text-negative-fg">{message}</p>)}
      </div>
    </fieldset>
  );
}
