import React from "react";
import { formatRatio, formatShare, readableTimestamp } from "../../lib/format-decimal";
import { marketName, type HostedRun, type Pilot, type PilotEvent, type PilotStatus } from "../../lib/forward-tracking";
import { DataTable } from "../data-table";
import { Change } from "../ui/change";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../ui/panel";

/** The 30-day pilot: what the system did, why, and whether it is running. The server calculated every figure. */

const day = (value: string): string => readableTimestamp(`${value}T00:00:00Z`)?.text.split(",")[0] ?? value;

export const PILOT_STATUS: Record<PilotStatus, { title: string; text: string; tone: "neutral" | "warning" | "blocked" }> = {
  NOT_CONNECTED: { title: "Not running here", text: "This server has no tracking folder. Start your own terminal to run the pilot.", tone: "warning" },
  NOT_STARTED: { title: "Not started yet", text: "No new prices have arrived. Nothing has been decided.", tone: "neutral" },
  WARMING_UP: { title: "Warming up", text: "Prices are being collected. The rule needs 28 days before its first decision.", tone: "neutral" },
  RUNNING: { title: "Running", text: "New days are evaluated as their prices are published, one day late.", tone: "neutral" },
  WAITING_FOR_DATA: { title: "Waiting for data", text: "No recent prices are stored. Check that your terminal is running and connected.", tone: "warning" },
  BLOCKED: { title: "Blocked", text: "The last update failed. No decision is made from missing data.", tone: "blocked" },
  COMPLETE: { title: "The 30 days are complete", text: "The figures below no longer change, except where funding arrives late.", tone: "neutral" },
};

const ACTION: Record<string, string> = { OPEN_LONG: "Opened long", OPEN_SHORT: "Opened short", CLOSE_LONG: "Closed long", CLOSE_SHORT: "Closed short" };
const EXIT: Record<string, string> = { RULE_TURNED: "The rule turned the other way", DATA_GAP: "Closed because prices are missing" };
const NEEDS: Record<string, { name: string; needs: string }> = {
  INVESTMENT: { name: "Investment portfolio", needs: "Not started. You have to set the amount and the rule; none is assumed." },
  PROP_FIRM: { name: "Prop firm simulation", needs: "Not started. You have to choose the FTMO program and the account size." },
};

function why(event: PilotEvent): string {
  const { evidence } = event;
  if (!evidence) return EXIT[event.reason] ?? event.reason;
  const close = formatRatio(evidence.close, 2) ?? evidence.close;
  const before = formatRatio(evidence.compared_close, 2) ?? evidence.compared_close;
  return event.side === "LONG"
    ? `The close of ${close} on ${day(evidence.decided_on)} was above ${before} on ${day(evidence.compared_on)}`
    : `The close of ${close} on ${day(evidence.decided_on)} was below ${before} on ${day(evidence.compared_on)}`;
}

function DailyJob({ hosted }: { hosted: HostedRun }) {
  const last = readableTimestamp(hosted.last_run_at)?.text;
  const failed = hosted.problem !== null;
  return (
    <div data-testid="pilot-job">
      <StateNotice tone={failed || hosted.stale ? "warning" : "neutral"} role="status"
        title={hosted.sequence === 0 ? "The daily job has not run" : hosted.stale ? "The daily job is late" : failed ? "The last daily run failed" : "The daily job is up to date"}>
        {last ? `Last run ${last}.` : "Nothing has been stored yet."}
        {hosted.stale && hosted.sequence > 0 ? " What is shown may be old." : null}
        {failed ? <span translate="no"> ({hosted.problem})</span> : null}
      </StateNotice>
    </div>
  );
}

export function PilotPanel({ pilot, hosted }: { pilot: Pilot; hosted?: HostedRun | null }) {
  const { declaration, report, status } = pilot;
  const account = report?.account ?? null;
  const { observations } = pilot;
  const gaps = (report?.markets ?? []).filter((row) => row.missing_days.length > 0);
  const state = PILOT_STATUS[status];
  const days = [...(report?.days ?? [])].reverse();
  const events = [...(report?.events ?? [])].reverse();
  return (
    <Panel title="30-day pilot" description={`Virtual money, research only. Warm-up from ${day(declaration.warm_up_first_day)}, then 30 days from ${day(declaration.active_first_day)} to ${day(declaration.active_last_day)}.`}>
      <div className="grid gap-4">
        <div data-testid="pilot-status">
          <StateNotice tone={state.tone} title={state.title} role="status">
            {state.text} {report?.data_through ? `Prices up to ${day(report.data_through)}.` : null}
            {report?.problem ? <span translate="no"> ({report.problem})</span> : null}
          </StateNotice>
        </div>
        {hosted ? <DailyJob hosted={hosted} /> : null}
        {observations && observations.contemporaneous.length + observations.recovered.length > 0 ? (
          <p className="ui m-0 text-sm text-fg-muted" data-testid="pilot-observations">
            Days first seen on the day after: {observations.contemporaneous.length}. Days fetched later: {observations.recovered.length}. A day fetched later counts the same, but nobody saw it at the time.
          </p>
        ) : null}
        {gaps.length > 0 ? <StateNotice tone="warning" title="Prices are missing" role="status">{gaps.map((row) => `${marketName(row.market)}: ${row.missing_days.map(day).join(", ")}`).join(". ")}.</StateNotice> : null}
        {account && report?.data_through && (report.settled === null || report.settled < report.data_through) ? (
          <p className="ui m-0 text-sm text-fg-muted" data-testid="pilot-funding">
            Funding is incomplete: {report.settled ? `counted up to ${day(report.settled)}` : "none counted yet"}. It is published once a month.
          </p>
        ) : null}
        {account ? (
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4" data-testid="pilot-account">
            <Metric label="Virtual account" value={<Change fraction={account.net_return} />} hint="Since the first decision, after costs" />
            <Metric label="Open positions" value={`${account.open_positions} of ${account.places}`} hint="A third of the account each, no borrowing" />
            <Metric label="Deepest fall" value={formatShare(account.max_drawdown)} hint={`Your limit is ${formatShare(declaration.drawdown_limit, 0)}`} />
            <Metric label="Limit" value={account.drawdown_limit_crossed ? "Crossed" : "Not crossed"} hint="Crossing it is shown and changes nothing" />
          </div>
        ) : null}
        {events.length > 0 ? (
          <DataTable caption="What it bought and sold" testId="pilot-actions" pinFirstColumn={false}>
            <thead><tr><th scope="col">Day</th><th scope="col">Market</th><th scope="col">Action</th><th scope="col" className="text-right">Price</th><th scope="col">Why</th><th scope="col" className="text-right">Result</th></tr></thead>
            <tbody>{events.map((event) => (
              <tr key={`${event.day}-${event.market}-${event.action}`}>
                <th scope="row" className="whitespace-nowrap">{day(event.day)}</th>
                <td>{marketName(event.market)}</td>
                <td className="whitespace-nowrap">{ACTION[`${event.action}_${event.side}`]}</td>
                <td className="num text-right">{formatRatio(event.price, 2) ?? event.price}</td>
                <td>{why(event)}</td>
                <td className="num text-right">{event.result ? <Change fraction={event.result} /> : null}</td>
              </tr>))}</tbody>
          </DataTable>
        ) : null}
        {days.length > 0 ? (
          <TechnicalDetails summary="Day by day">
            <DataTable caption="Daily summary" captionHidden testId="pilot-days">
              <thead><tr><th scope="col">Day</th><th scope="col" className="text-right">That day</th><th scope="col" className="text-right">In total</th><th scope="col" className="text-right">Below the high</th><th scope="col" className="text-right">Positions</th><th scope="col" className="text-right">Actions</th></tr></thead>
              <tbody>{days.map((row) => (
                <tr key={row.day}>
                  <th scope="row" className="whitespace-nowrap">{day(row.day)}</th>
                  <td className="num text-right"><Change fraction={row.change} /></td>
                  <td className="num text-right"><Change fraction={row.total} /></td>
                  <td className="num text-right">{formatShare(row.drawdown)}</td>
                  <td className="num text-right">{row.open_positions}</td>
                  <td className="num text-right">{row.actions}</td>
                </tr>))}</tbody>
            </DataTable>
          </TechnicalDetails>
        ) : null}
        <ul className="ui m-0 grid max-w-[75ch] gap-1 pl-5 text-sm text-fg-muted">
          <li>This watches whether the daily process works. 30 days cannot show that a rule makes money, and this rule was rejected in its test.</li>
          <li>It is not paper trading. Nothing seen here changes the rule.</li>
          {pilot.not_started.map((item) => NEEDS[item.account] ? <li key={item.account}><strong>{NEEDS[item.account].name}</strong>: {NEEDS[item.account].needs}</li> : null)}
        </ul>
        <TechnicalDetails>
          <p className="m-0 break-all text-xs">Pilot {declaration.hash}. The newest day includes the cost of closing.</p>
        </TechnicalDetails>
      </div>
    </Panel>
  );
}
