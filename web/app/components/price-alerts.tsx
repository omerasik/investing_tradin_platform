"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { formatPrice, readableTimestamp } from "../lib/format-decimal";
import { alertRefusal, alertRule, typedLevel, type PriceAlert } from "../lib/price-alerts";
import { Field, INPUT, Problem } from "./personal-portfolio/portfolio-forms";
import { noChartText } from "../lib/share-price-chart";
import { StatusPill } from "./ui/badge";
import { buttonClass } from "./ui/button";
import { Panel } from "./ui/panel";

const dayText = (day: string) => readableTimestamp(`${day}T00:00:00Z`)?.text.split(",")[0] ?? day;

/** Null on success, otherwise what to tell the reader. Nothing is assumed saved without the server's answer. */
async function send(body: Record<string, unknown>): Promise<string | null> {
  try {
    const response = await fetch("/api/personal-price-alerts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return response.ok ? null : alertRefusal(((await response.json().catch(() => null)) as { detail?: unknown } | null)?.detail);
  } catch { return "Not saved. Try again."; }
}

function AlertRow({ alert, named }: { alert: PriceAlert; named: boolean }) {
  const router = useRouter();
  const [busy, startTransition] = React.useTransition();
  const [problem, setProblem] = useState<string | null>(null);
  const level = alert.level_now ?? alert.level;
  const split = alert.level_now !== null && alert.level_now !== alert.level;
  const words = alert.state === "REACHED" ? `Closed at ${formatPrice(alert.reached_close)} ${alert.currency} on ${dayText(alert.reached_day ?? "")}.`
    : alert.state === "WAITING" ? `Not reached up to ${dayText(alert.checked_until ?? "")}. Last close ${formatPrice(alert.last_close)} ${alert.currency}.`
      : noChartText(alert.reason ?? "");
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-4 py-2.5" data-testid="price-alert" data-state={alert.state}>
      <span className="min-w-0 text-sm font-medium text-fg">
        {named ? <><Link href={`/instruments/${encodeURIComponent(alert.instrument_id)}/fundamentals`} className="text-accent-fg">{alert.symbol}</Link> at </> : null}
        <span className="num" title={`Exact: ${level} ${alert.currency}`}>{formatPrice(level)} {alert.currency}</span> {alertRule(alert)}
        <StatusPill status={alert.state} label={alert.state === "REACHED" ? "Reached" : alert.state === "WAITING" ? "Waiting" : "Not checked"} tone={alert.state === "REACHED" ? "positive" : alert.state === "WAITING" ? "neutral" : "warning"} className="ml-3 text-xs" />
      </span>
      <button type="button" className={buttonClass()} disabled={busy} aria-label={`Remove the alert for ${alert.symbol} at ${formatPrice(level)} ${alert.currency}`}
        onClick={() => startTransition(async () => {
          const failed = await send({ alert_id: alert.alert_id, active: false });
          setProblem(failed);
          if (!failed) startTransition(() => router.refresh());
        })}>Remove</button>
      <span className="col-span-2 min-w-0 text-xs text-fg-muted">
        {words}{split ? ` You typed ${formatPrice(alert.level)}; a split converted it.` : ""}
        {alert.days_without_price > 0 && alert.state === "WAITING" ? ` ${alert.days_without_price} trading ${alert.days_without_price === 1 ? "day has" : "days have"} no recorded price and could not be checked.` : ""}
      </span>
      <Problem>{problem}</Problem>
    </li>
  );
}

function AlertForm({ instrumentId, currency }: { instrumentId: string; currency: string }) {
  const router = useRouter();
  const [level, setLevel] = useState(""); const [problem, setProblem] = useState<string | null>(null);
  // One id for one wish: a repeated send after a lost answer sets nothing twice.
  const [wish, setWish] = useState<{ level: string; id: string } | null>(null);
  const [busy, startTransition] = React.useTransition();
  return (
    <form className="flex flex-wrap items-end gap-3 px-4 py-3" data-testid="price-alert-form" onSubmit={(event) => {
      event.preventDefault();
      const typed = typedLevel(level);
      if (typed === null) return setProblem("Enter a price above zero, for example 150.50.");
      const current = wish?.level === typed ? wish : { level: typed, id: crypto.randomUUID() };
      setWish(current);
      startTransition(async () => {
        const failed = await send({ alert_id: current.id, active: true, instrument_id: instrumentId, level: typed });
        setProblem(failed);
        if (failed) return;
        setLevel(""); setWish(null);
        startTransition(() => router.refresh());
      });
    }}>
      <Field label={`Tell me when it closes at (${currency})`} className="w-56"><input className={INPUT} inputMode="decimal" autoComplete="off" value={level} onChange={(event) => { setLevel(event.target.value); setProblem(null); }} data-testid="price-alert-level" /></Field>
      <button type="submit" className={buttonClass({ variant: "primary" })} disabled={busy}>{busy ? "Saving…" : "Set alert"}</button>
      <Problem testId="price-alert-problem">{problem}</Problem>
    </form>
  );
}

/** The alerts of one company with the form to add one, or all of them. ``alerts`` is null when they could not be read. */
export function PriceAlerts({ alerts, form }: { alerts: PriceAlert[] | null; form?: { instrumentId: string; currency: string } }) {
  return (
    <Panel id="price-alerts" title="Price alerts" className="mb-5" bodyClassName="p-0" data-testid="price-alerts"
      description="Checked against the recorded daily closes when you open the terminal. A reached alert stays here and under Needs attention until you remove it. Nothing is sent and nothing is bought or sold.">
      {form ? <AlertForm {...form} /> : null}
      {alerts === null ? <p className="ui m-0 border-t border-line-subtle px-4 py-3 text-sm text-fg-muted first:border-0">Your price alerts could not be read just now.</p>
        : alerts.length > 0 ? <ul aria-label="Your price alerts" className="ui m-0 list-none divide-y divide-line-subtle border-t border-line-subtle p-0 first:border-0">{alerts.map((alert) => <AlertRow key={alert.alert_id} alert={alert} named={!form} />)}</ul> : null}
    </Panel>
  );
}
