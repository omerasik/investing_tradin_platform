"use client";

import React, { useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { addReport, searchHref } from "../../lib/strategy-searches";
import { Button } from "../ui/button";

/** Choosing the report file of a search. The server checks it before it is stored. */
export function AddReport({ primary = false }: { primary?: boolean }) {
  const router = useRouter(); const input = useRef<HTMLInputElement>(null); const problemId = useId();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  async function send(file: File | undefined) {
    if (!file) return;
    setBusy(true); setProblem(null);
    const answer = await file.text().then(addReport, () => ({ ok: false as const, message: "The file could not be read." }));
    if (answer.ok) { router.push(searchHref(answer.id)); return; }
    setProblem(answer.message); setBusy(false);
    if (input.current) input.current.value = ""; // the same file can be chosen again
  }
  return (
    <div className="grid justify-items-start gap-2">
      <input ref={input} type="file" accept=".json,application/json" className="sr-only" tabIndex={-1} aria-label="Report file" aria-describedby={problem ? problemId : undefined} disabled={busy} onChange={(event) => void send(event.target.files?.[0])} data-testid="report-file" />
      <Button variant={primary ? "primary" : "secondary"} disabled={busy} onClick={() => input.current?.click()} data-testid="add-report">{busy ? "Checking the file" : "Add a report"}</Button>
      {problem ? <p id={problemId} role="alert" className="ui m-0 max-w-[60ch] text-sm text-negative-fg">{problem}</p> : null}
    </div>
  );
}
