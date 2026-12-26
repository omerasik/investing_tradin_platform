"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { DataTable } from "../data-table";
import { buttonClass } from "../ui/button";
import { formatRatio, formatShare, readableTimestamp, trimDecimal } from "../../lib/format-decimal";
import { newIdempotencyKey } from "../../lib/personal-portfolio";
import { buildRatePayload, type CombinedPortfolios, type CombinedRow } from "../../lib/combined-portfolios";
import { Field, INPUT, Problem, post } from "./portfolio-forms";

const day = (value: string) => readableTimestamp(`${value}T00:00:00Z`)?.text ?? value;

function RateForm({ from, to, today, onDone, onCancel }: { from: string; to: string; today: string; onDone: () => void; onCancel: () => void }) {
  const [reversed, setReversed] = useState(false);
  const [rate, setRate] = useState(""); const [asOf, setAsOf] = useState(today); const [note, setNote] = useState("");
  const [key] = useState(newIdempotencyKey);
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const [currency, quote] = reversed ? [to, from] : [from, to];
  return (
    <form className="flex flex-col gap-3 whitespace-normal py-1" data-testid="rate-form" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      const built = buildRatePayload({ currency, quote_currency: quote, rate, as_of: asOf, source_note: note }, today);
      if ("error" in built) return setErr(built.error);
      setBusy(true);
      const r = await post({ action: "record_rate", ...built.payload, idempotency_key: key });
      setBusy(false);
      if (!r.ok) return setErr(r.message);
      onDone();
    }}>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Rate" className="w-44">
          <select className={INPUT} value={reversed ? "reversed" : "direct"} onChange={(e) => setReversed(e.target.value === "reversed")}>
            <option value="direct">{`1 ${from} in ${to}`}</option>
            <option value="reversed">{`1 ${to} in ${from}`}</option>
          </select>
        </Field>
        <Field label={`1 ${currency} = … ${quote}`} className="w-36"><input autoFocus className={INPUT} inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} data-testid="rate-value" /></Field>
        <Field label="Date of the rate" className="w-40"><input className={INPUT} type="date" max={today} value={asOf} onChange={(e) => setAsOf(e.target.value)} /></Field>
        <Field label="Where you read it" className="w-56"><input className={INPUT} value={note} maxLength={120} placeholder="Central bank" onChange={(e) => setNote(e.target.value)} data-testid="rate-source" /></Field>
        <button className={buttonClass({ variant: "primary", size: "md" })} disabled={busy} type="submit" data-testid="rate-submit">{busy ? "Saving…" : "Save rate"}</button>
        <button className={buttonClass({ size: "md" })} type="button" onClick={onCancel}>Cancel</button>
      </div>
      <Problem testId="rate-error">{err}</Problem>
    </form>
  );
}

function RateCell({ row, target, editing, onEdit }: { row: CombinedRow; target: string; editing: boolean; onEdit: () => void }) {
  if (row.currency === target) return <span className="text-fg-muted">Same currency</span>;
  return (
    <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {row.rate ? (
        <span title={`${row.rate.rate}. Entered by you, unverified.`}>
          <span className="num whitespace-nowrap">1 {row.rate.currency} = {trimDecimal(row.rate.rate)} {row.rate.quote_currency}</span>
          <span className="block text-xs text-fg-muted">{day(row.rate.as_of)}, {row.rate.source_note}</span>
        </span>
      ) : null}
      <button type="button" className={buttonClass({ size: "xs" })} aria-expanded={editing} data-testid={`rate-${row.currency}`}
        aria-label={`${row.rate ? "Update the" : "Enter"} rate between ${row.currency} and ${target}`} onClick={onEdit}>{row.rate ? "Update" : "Enter rate"}</button>
    </span>
  );
}

/** One line per portfolio: its own value, the rate that was used and the result. Rates are entered where they are missing. */
export function CombinedTable({ combined, today }: { combined: CombinedPortfolios; today: string }) {
  const router = useRouter();
  const [editing, setEditing] = useState<string | null>(null);
  const target = combined.currency;
  return (
    <DataTable caption={`Portfolios in ${target}`} captionHidden ariaLabel={`Portfolios in ${target}`} testId="combined-table" className="mb-0 rounded-none border-0">
      <thead><tr>
        <th scope="col">Portfolio</th><th scope="col" className="!text-right">In {target}</th><th scope="col" className="!text-right">Share</th>
        <th scope="col" className="!text-right">Own value</th><th scope="col">Rate used</th>
      </tr></thead>
      <tbody>
        {combined.rows.map((row) => (
          <React.Fragment key={row.portfolio_id}>
            <tr>
              <th scope="row"><Link href={`/portfolios?selected=${encodeURIComponent(row.portfolio_id)}`} className="text-accent-fg" translate="no">{row.name}</Link></th>
              <td className="num whitespace-nowrap text-right" title={row.value ?? row.unavailable_reason ?? undefined}>{row.value === null ? <span className="text-fg-muted">Not known</span> : formatRatio(row.value)}</td>
              <td className="num text-right">{formatShare(row.weight) ?? <span className="text-fg-muted" title="Known once the total is known"><span aria-hidden="true">–</span><span className="sr-only">Not known</span></span>}</td>
              <td className="num whitespace-nowrap text-right" title={row.own_value ?? undefined}>{row.own_value === null ? <Link href={`/portfolios?selected=${encodeURIComponent(row.portfolio_id)}`} className="text-accent-fg">Enter its prices</Link> : `${formatRatio(row.own_value)} ${row.currency}`}</td>
              <td><RateCell row={row} target={target} editing={editing === row.portfolio_id} onEdit={() => setEditing(editing === row.portfolio_id ? null : row.portfolio_id)} /></td>
            </tr>
            {editing === row.portfolio_id ? (
              <tr><td colSpan={5} className="!bg-surface-inset"><RateForm from={row.currency} to={target} today={today} onDone={() => { setEditing(null); router.refresh(); }} onCancel={() => setEditing(null)} /></td></tr>
            ) : null}
          </React.Fragment>
        ))}
      </tbody>
    </DataTable>
  );
}
