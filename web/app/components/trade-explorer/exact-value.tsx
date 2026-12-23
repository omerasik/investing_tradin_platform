"use client";

import React, { useState } from "react";
import {
  formatEquityMultiple, formatPercent, formatPrice, formatShare, signOf,
} from "../../lib/format-decimal";
import { Missing } from "../browse";

/** ``percent`` is a change and shows its plus sign; ``share`` and ``cost`` are levels and do not. */
export type ExactKind = "percent" | "share" | "cost" | "price" | "equity";

const FORMAT: Record<ExactKind, (value: string) => string | null> = {
  percent: (value) => formatPercent(value),
  price: formatPrice,
  equity: formatEquityMultiple,
  share: (value) => formatShare(value),
  cost: (value) => formatShare(value, 3),
};

/**
 * A readable number whose exact canonical decimal string stays one hover/focus/tap away.
 * The canonical string is never altered: it is the tooltip, the `data-exact` attribute and the copy payload.
 * Sign is shown with a glyph as well as colour. A missing or malformed value reads Unavailable, never zero.
 */
export function ExactValue({ exact, kind, label, signed = false }: {
  exact: string | null | undefined; kind: ExactKind; label: string; signed?: boolean;
}) {
  const [copied, setCopied] = useState<"idle" | "done" | "failed">("idle");
  if (exact === null || exact === undefined || exact === "") return <Missing>Unavailable</Missing>;
  const display = FORMAT[kind](exact);
  if (display === null) return <span className="text-fg-muted" title={`Not a plain decimal: ${exact}`}>Unavailable</span>;
  const sign = signed ? signOf(exact) : null;

  async function copy() {
    try {
      await navigator.clipboard.writeText(exact as string);
      setCopied("done");
    } catch {
      setCopied("failed");
    }
    setTimeout(() => setCopied("idle"), 2500);
  }

  return (
    <span className="xv" data-sign={sign ?? undefined} data-exact={exact}>
      <span className="xv-text num" title={`Exact: ${exact}`}>{display}</span>
      <button type="button" className="xv-copy" onClick={copy} aria-label={`Copy exact ${label}: ${exact}`} title="Copy exact value">
        <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true" focusable="false">
          <rect x="5" y="5" width="9" height="9" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.4" />
          <path d="M3 10.5V3.5A1.5 1.5 0 0 1 4.5 2H11" fill="none" stroke="currentColor" strokeWidth="1.4" />
        </svg>
      </button>
      <span className="sr-only" role="status" aria-live="polite">
        {copied === "done" ? `Copied exact ${label}` : copied === "failed" ? "Copy is unavailable in this browser; the exact value is in the tooltip" : ""}
      </span>
      {copied !== "idle" ? <span className="xv-toast" aria-hidden="true">{copied === "done" ? "Copied" : "Copy unavailable"}</span> : null}
    </span>
  );
}

/** The recorded values digit for digit, each with its copy button. A value that was never recorded says so. */
export function ExactValues({ items }: { items: { label: string; exact: string | null | undefined }[] }) {
  return (
    <dl className="ui m-0 grid gap-x-6 gap-y-2 sm:grid-cols-2" data-testid="exact-values">
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <dt className="ui text-xs text-fg-muted">{item.label}</dt>
          <dd className="ui num m-0 flex items-baseline gap-2 text-sm text-fg [overflow-wrap:anywhere]">
            {item.exact ?? <Missing />}
            {item.exact ? <CopyExact exact={item.exact} label={item.label} /> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function CopyExact({ exact, label }: { exact: string; label: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  const text = state === "done" ? "Copied" : state === "failed" ? "Copy unavailable" : "Copy";
  return (
    <>
      <button type="button" className="xv-copy xv-copy-visible" aria-label={`${text} exact ${label}`}
        onClick={async () => {
          try { await navigator.clipboard.writeText(exact); setState("done"); } catch { setState("failed"); }
          setTimeout(() => setState("idle"), 2500);
        }}>
        {text}
      </button>
    </>
  );
}
