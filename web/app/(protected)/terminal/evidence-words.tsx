import React from "react";
import { Missing } from "../../components/browse";
import { StatusPill } from "../../components/ui/badge";
import { reasonText } from "../../lib/research-reasons";
import { codeWords, type Tone } from "../../lib/status-language";

/**
 * The recorded states of candidate review in plain words. The server decides every state; this only
 * names it. The exact code stays in the tooltip and in ``data-state``, and states that mean different
 * things (nothing stored, stored but refused, stored and incomplete) never share a name.
 */
const WORDS: Record<string, [label: string, tone: Tone]> = {
  READY: ["Ready", "positive"],
  BLOCKED: ["Blocked", "blocked"],
  DONE: ["Done", "positive"],

  SEARCH_ONLY: ["Searched only", "neutral"],
  SEARCH_NON_AUTHORITATIVE: ["Search result only", "neutral"],
  DECIMAL_SELECTION_ESTABLISHED: ["Recalculated exactly", "positive"],
  FAIL_CLOSED_AUTHORITY_NOT_ESTABLISHED: ["Recalculation did not confirm it", "negative"],
  NO_DECIMAL_RERUN_RECORDED: ["Not recalculated yet", "neutral"],
  WALK_FORWARD_DEVELOPMENT: ["Retested on later periods", "neutral"],
  NO_WALK_FORWARD_REPORT_RECORDED: ["Not retested yet", "neutral"],
  NONE_VALIDATED: ["Not validated", "neutral"],
  HOLDOUT_REJECTED: ["Failed on unseen data", "negative"],
  REJECTED: ["Failed on unseen data", "negative"],
  INCUBATING: ["In the paper test", "accent"],
  INCUBATION_INCOMPLETE: ["Paper test not finished", "warning"],
  INCUBATION_EVIDENCE_FAILED: ["Paper test failed", "negative"],
  FORWARD_EVIDENCE_INCOMPLETE: ["Paper evidence incomplete", "warning"],
  ELIGIBLE_FOR_OWNER_AUTHORIZED_VALIDATION_DECISION: ["Ready for the owner's decision", "accent"],
  EVIDENCE_INCONSISTENT: ["Records contradict each other", "negative"],

  GROSS_ONLY: ["Before costs", "warning"],
  GROSS_NON_PROMOTABLE: ["Before costs", "warning"],
  COST_SCENARIO_APPLIED_UNVERIFIED: ["Assumed costs, not verified", "warning"],
  VERIFIED_FEES_NOT_COST_COMPLETE: ["Verified fees only", "warning"],
  POSITIVE_GROSS_HEADROOM: ["Some room for costs", "neutral"],
  NO_POSITIVE_GROSS_HEADROOM: ["No room for costs", "negative"],

  NOT_LOADED: ["Nothing stored", "neutral"],
  REFUSED: ["Stored record refused", "negative"],
  INCOMPLETE: ["Incomplete", "warning"],
  PASS: ["Matches", "positive"],
  FAIL: ["Does not match", "negative"],
  NON_COSTABLE: ["Cannot be costed", "neutral"],
  NON_COSTABLE_EVIDENCE: ["Cannot be costed", "neutral"],
  NOT_COSTABLE: ["Cannot be costed", "neutral"],
  CONFIRMED: ["Confirmed", "positive"],
  VERIFIED: ["Verified", "positive"],
  MISSING: ["Not recorded", "neutral"],
  REALIZED: ["From closed trades", "neutral"],
  PROPOSED_SENSITIVITY_SCENARIO: ["Proposed, not approved", "warning"],
  NOT_APPLICABLE_FLAT: ["No open position", "neutral"],

  ALLOWED: ["Within the limits", "positive"],
  UNRESOLVED: ["Cannot be decided", "warning"],
  ACTIVE: ["Active", "positive"],
  UNCONFIGURED: ["Values missing", "blocked"],
  NO_POLICY: ["No rules set", "neutral"],

  NOT_RECORDED: ["Not recorded", "neutral"],
  DRAFT: ["Draft, not authorized", "neutral"],
  AUTHORIZED: ["Authorized", "positive"],
  OPEN: ["Decision needed", "blocked"],
  SATISFIED: ["Decided", "positive"],

  QUEUED: ["Waiting to start", "neutral"],
  RUNNING: ["Running", "accent"],
  SUCCEEDED: ["Finished", "positive"],
  STOPPED: ["Stopped", "neutral"],
  EXITED: ["Ended", "warning"],
};

export function stateWords(code: string): string {
  return WORDS[code]?.[0] ?? codeWords(code);
}

export function State({ code, label }: { code: string; label?: string }) {
  const known = WORDS[code];
  return <StatusPill status={code} label={label ?? stateWords(code)} tone={known?.[1]} wrap />;
}

/** What the owner decides, by the code the records use for it. */
const DECISIONS: Record<string, string> = {
  "OR-6": "Fees and slippage",
  "OR-7": "Rules of the test on unseen data",
  "OR-9": "Which candidates to watch",
  "OR-11": "Paper account and risk limits",
};

/** A recorded gate such as "OR-6 fee schedule" in plain words, with its code beside it. */
export function Decision({ gate }: { gate: string }) {
  const code = /^OR-\d+/.exec(gate)?.[0];
  const text = code ? DECISIONS[code] : undefined;
  return text ? <span title={gate}>{text} <span className="whitespace-nowrap text-fg-subtle">({code})</span></span> : <>{gate}</>;
}

export function Decisions({ gates }: { gates: readonly string[] }) {
  if (!gates.length) return <Missing>None</Missing>;
  return <>{gates.map((gate, index) => <React.Fragment key={gate}>{index ? ", " : null}<Decision gate={gate} /></React.Fragment>)}</>;
}

/** Recorded reasons as sentences. The exact code is in each tooltip. */
export function ReasonList({ codes, empty = "No reason is recorded." }: { codes: readonly string[]; empty?: string }) {
  if (!codes.length) return <p className="ui m-0 text-fg-muted">{empty}</p>;
  return (
    <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 marker:text-fg-subtle">
      {codes.map((code) => <li key={code} className="ui" title={code}>{reasonText(code)}</li>)}
    </ul>
  );
}

/** Counts by recorded state, for example "2 in the paper test". ``words`` renames a code that means something else here. */
export function countWords(record: Record<string, number> | undefined, words: Record<string, string> = {}): string | undefined {
  const entries = Object.entries(record ?? {}).filter(([, count]) => count > 0);
  return entries.length ? entries.map(([code, count]) => `${count} ${words[code] ?? stateWords(code).toLowerCase()}`).join(", ") : undefined;
}

/** A recorded delay in microseconds, in seconds. */
export function delayText(micros: number): string {
  return `${micros / 1_000_000} s`;
}

/** A shortened identity; the full one is in the tooltip. */
export function ShortId({ value }: { value: string | null | undefined }) {
  return value ? <code className="num text-2xs" title={value}>{value.slice(0, 8)}&hellip;</code> : <Missing />;
}
