"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Button } from "../ui/button";
import { DecisionFormView } from "./decision-form";

/** Saving the shown version. The server runs it again and stores its own result. ``candles`` is the hash of the prices it was shown for. */
export function SaveTest({ body, name, candles }: { body: Record<string, unknown>; name: string; candles: string }) {
  const [state, setState] = useState<"CLOSED" | "OPEN" | "SAVED">("CLOSED");
  return (
    <section aria-label="Save this test" className="border-t border-line-subtle p-4">
      {state === "SAVED" ? <p role="status" className="ui m-0 text-sm text-fg">Test saved. <Link href="/strategy-lab/saved">See your saved tests</Link></p>
        : state === "OPEN" ? (
          <DecisionFormView label="Save this test" submit="Save test" onDone={() => setState("SAVED")} onCancel={() => setState("CLOSED")}
            start={{ name: name.slice(0, 80).trim(), verdict: "", reason: "", next_question: "" }} payload={{ action: "record", ...body, candles_sha256: candles }} />
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={() => setState("OPEN")} data-testid="save-test">Save this test</Button>
            <p className="ui m-0 text-xs text-fg-muted">Save the ones you reject too. Then you will not try them again by accident.</p>
          </div>
        )}
    </section>
  );
}
