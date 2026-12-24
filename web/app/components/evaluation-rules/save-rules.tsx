"use client";

import React, { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type { RulesForm } from "../../lib/evaluation-rules";
import { readCalculationAnswer, type RebalanceReason } from "../../lib/rebalance";
import { badSavedRules, sameRules, savedRulesRefusal, typedRules, type Rulebook, type SavedRules } from "../../lib/saved-rules";
import { RemoveItem, sendRevision } from "../revision-log";
import { Button } from "../ui/button";
import { Panel } from "../ui/panel";
import { TextField } from "../ui/text-field";

const API = "/api/prop-firm/rulebooks";

/** Keep the typed rules under a name, or add them as the next version of the picked ones. */
export function SaveRules({ form, book, note, onSaved, onRefused }: { form: RulesForm; book: Rulebook | undefined; note: string | null; onSaved: (saved: SavedRules, note: string) => void; onRefused: (reasons: RebalanceReason[]) => void }) {
  const router = useRouter();
  const latest = book?.versions[0];
  const [name, setName] = useState(latest?.name ?? "");
  const [problem, setProblem] = useState<string>(); const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false); const [removing, setRemoving] = useState(false);
  // The same entry keeps its key, so that sending it again never stores it twice.
  const sent = useRef<{ body: string; key: string }>({ body: "", key: "" });
  const unchanged = latest !== undefined && sameRules(form, latest) && name.trim() === latest.name;

  const save = async () => {
    if (!name.trim()) return setProblem("Enter a name.");
    const payload = { ...(latest ? { action: "change", rulebook_id: latest.rulebook_id, expected_revision: latest.revision } : { action: "record" }), name: name.trim(), ...typedRules(form) };
    const body = JSON.stringify(payload);
    if (sent.current.body !== body) sent.current = { body, key: globalThis.crypto.randomUUID() };
    setBusy(true); setFailure(null);
    const answer = await sendRevision(API, { ...payload, idempotency_key: sent.current.key });
    setBusy(false);
    if (answer.ok && !badSavedRules(answer.value)) {
      const saved = answer.value as SavedRules;
      onSaved(saved, latest ? `Saved as version ${saved.revision}. The earlier version stays readable.` : "Rules saved.");
      return router.refresh();
    }
    if (answer.ok) return setFailure("The answer was not readable. Reload the page to see whether the rules were saved.");
    const refused = readCalculationAnswer(422, { detail: answer.detail }, () => ({ ok: false, reason: "" }));
    if (refused.kind === "REFUSED") { onRefused(refused.reasons); return setFailure("Not saved. Only complete rules can be saved. What is missing is marked above."); }
    setFailure(`Not saved. ${savedRulesRefusal(answer.detail)}`);
  };

  return (
    <Panel title={latest ? "Your saved rules" : "Save these rules"} description={latest ? "When the firm changes its rules, change them above and save a new version." : "Then you do not have to type them again."}>
      {removing && latest ? (
        <RemoveItem api={API} item={{ rulebook_id: latest.rulebook_id, expected_revision: latest.revision }} noun="rules" back="/strategy-lab/evaluation" refusal={savedRulesRefusal} onCancel={() => setRemoving(false)}>
          They disappear from the list. What you typed above stays until you leave the page.
        </RemoveItem>
      ) : (
        <form className="flex flex-col gap-3" aria-label="Save these rules" noValidate onSubmit={(event) => { event.preventDefault(); if (!busy) void save(); }}>
          <div className="max-w-md"><TextField id="rules_name" label="Name" maxLength={80} value={name} problem={problem} onChange={(value) => { setName(value); setProblem(undefined); setFailure(null); }} /></div>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" disabled={busy || unchanged} data-testid="rules-save">{busy ? "Saving…" : latest ? "Save new version" : "Save rules"}</Button>
            {latest ? <Button onClick={() => setRemoving(true)} data-testid="rules-remove">Remove</Button> : null}
          </div>
          {failure ? <p role="alert" className="ui m-0 text-sm text-negative-fg">{failure}</p>
            : note && unchanged ? <p role="status" className="ui m-0 text-sm text-fg">{note}</p>
            : unchanged ? <p className="ui m-0 text-xs text-fg-muted">Nothing changed since version {latest.revision}.</p> : null}
        </form>
      )}
    </Panel>
  );
}
