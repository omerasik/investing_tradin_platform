"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "./ui/button";
import { TextField } from "./ui/text-field";

const UNKNOWN = "The server did not answer, so it is not known whether this was saved. Save again: the same entry is never stored twice.";

/** One version sent to an append-only log. A refusal comes back as the server worded it. */
export async function sendRevision(api: string, body: Record<string, unknown>): Promise<{ ok: true; value: unknown } | { ok: false; detail: unknown }> {
  try {
    const response = await fetch(api, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (response.ok) return { ok: true, value: await response.json().catch(() => null) };
    return { ok: false, detail: ((await response.json().catch(() => ({}))) as Record<string, unknown>).detail };
  } catch { return { ok: false, detail: UNKNOWN }; }
}

/** Take an item off its list. Its versions stay readable. */
export function RemoveItem({ api, item, noun, back, refusal, onCancel, children }: {
  api: string; item: Record<string, unknown>; noun: string; back: string; refusal: (detail: unknown) => string; onCancel: () => void; children: React.ReactNode;
}) {
  const router = useRouter();
  const [reason, setReason] = useState(""); const [problem, setProblem] = useState<string>(); const [busy, setBusy] = useState(false);
  const [key] = useState(() => globalThis.crypto.randomUUID());
  return (
    <form className="flex flex-col gap-3" aria-label={`Remove this ${noun}`} noValidate onSubmit={async (event) => {
      event.preventDefault();
      if (!reason.trim()) return setProblem("Enter a reason.");
      setBusy(true);
      const answer = await sendRevision(api, { action: "remove", ...item, reason: reason.trim(), idempotency_key: key });
      setBusy(false);
      if (!answer.ok) return setProblem(`Not removed. ${refusal(answer.detail)}`);
      router.push(back); router.refresh();
    }}>
      <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted">{children}</p>
      <div className="max-w-md"><TextField id="void_reason" label="Why?" maxLength={200} value={reason} problem={problem} onChange={(value) => { setReason(value); setProblem(undefined); }} /></div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={busy} data-testid={`${noun === "trade" ? "journal" : noun}-remove-confirm`}>{busy ? "Removing…" : `Remove ${noun}`}</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
