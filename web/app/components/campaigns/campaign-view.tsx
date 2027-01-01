"use client";

import React, { useCallback, useEffect, useState } from "react";
import { REJECTION_NAMES, STANDING_NAMES, STATE_NAMES, campaignRequest, duration, problemText, type CampaignDetail, type CampaignOptions } from "../../lib/campaigns";
import { formatShare } from "../../lib/format-decimal";
import { Button } from "../ui/button";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { CampaignResults } from "./campaign-results";
import { formatCount } from "./numbers";

const EXPLAIN: Record<string, string> = {
  QUEUED: "It has not started. Start it to go on.",
  STARTING: "A process of its own is starting.",
  RUNNING: "You can leave this page. The run goes on.",
  PAUSED: "Nothing is calculated. What is done is kept.",
  CANCELLED: "It was stopped for good. What was done can still be read.",
  FAILED: "The run ended with an error. What is done is kept, and it can be tried again.",
  COMPLETED: "Every evaluation was calculated once.",
  INTERRUPTED: "Its process is gone. What is done is kept. Continue to calculate the rest.",
};
const STOPPED: Record<string, string> = {
  pause_requested: "You paused it.", memory_budget: "The memory limit was reached.", storage_budget: "The disk limit was reached.",
  time_budget: "The time limit was reached.", interrupted: "The run was interrupted.",
};

export function CampaignView({ initial, measures }: { initial: CampaignDetail; measures: CampaignOptions["measures"] | null }) {
  const [campaign, setCampaign] = useState(initial);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const key = campaign.campaign_hash;
  const state = campaign.state;
  const moving = state === "RUNNING" || state === "STARTING";

  const refresh = useCallback(async () => {
    const answer = await campaignRequest<CampaignDetail>(`?view=status&campaign=${key}`);
    if (answer.ok) setCampaign(answer.value);
  }, [key]);
  useEffect(() => {
    if (!moving) return undefined;
    const timer = window.setInterval(refresh, 2000);
    return () => window.clearInterval(timer);
  }, [moving, refresh]);

  async function act(action: "pause" | "resume" | "cancel") {
    setBusy(true); setProblem(null); setSure(false);
    const answer = await campaignRequest<unknown>(`?action=${action}&campaign=${key}`, {});
    if (!answer.ok) setProblem(problemText(answer.code));
    await refresh(); setBusy(false);
  }

  const counts = campaign.counts;
  const done = campaign.completed;
  const recorded = counts.data === "RECORDED";
  const testFiles = counts.data === "SYNTHETIC_FILES";
  const luck = campaign.report?.luck;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <Panel title={<span translate="no">{campaign.name}</span>} description={recorded ? "Recorded prices. Exploration only." : testFiles ? "Invented test files. Research only." : "Invented test markets. Research only."}>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          <div data-testid="campaign-state">
            <StateNotice tone={state === "FAILED" ? "blocked" : state === "INTERRUPTED" || state === "PAUSED" ? "warning" : "neutral"} title={STATE_NAMES[state]} role="status">
              {EXPLAIN[state]} {campaign.reason ? STOPPED[campaign.reason] ?? <span translate="no">{campaign.reason}</span> : null}
              {campaign.requested ? " It stops after the parts in hand." : null}
              {campaign.problem ? " The process did not start. The file campaigns.log says why." : null}
            </StateNotice>
          </div>
          <div>
            <progress className="h-2 w-full accent-accent" value={done} max={Math.max(1, campaign.evaluations)} aria-label="Progress" />
            <p className="ui m-0 mt-1 text-sm text-fg-muted" data-testid="campaign-progress">{`${formatCount(done)} of ${formatCount(campaign.evaluations)} evaluations calculated`}</p>
          </div>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-3" data-testid="campaign-measured">
            <Metric label="Speed" value={campaign.evaluations_per_second === null ? "Not measured yet" : `${formatCount(campaign.evaluations_per_second)} a second`} hint="Average of the time worked" />
            <Metric label="Time left" value={state === "COMPLETED" ? "None" : duration(campaign.seconds_remaining)} hint="At the measured speed" />
            <Metric label="Time worked" value={campaign.active_seconds ? duration(campaign.active_seconds) : "Not measured yet"} />
            <Metric label="Processors" value={campaign.workers ?? "Not started"} hint={measures?.processor_time_of_workers === false ? "Processor time of helpers is not measured here" : `Processor time ${duration(campaign.cpu_seconds)}`} />
            <Metric label="Most memory used" value={measures?.memory === false || !campaign.peak_memory_mb ? "Not measured" : `${formatCount(campaign.peak_memory_mb)} MB`} />
            <Metric label="Disk used by all campaigns" value={`${campaign.storage_mb.toFixed(1)} MB`} />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {state === "RUNNING" ? <Button data-testid="campaign-pause" disabled={busy || Boolean(campaign.requested)} onClick={() => act("pause")}>Pause</Button> : null}
            {["QUEUED", "PAUSED", "INTERRUPTED", "FAILED"].includes(state) ? <Button variant="primary" data-testid="campaign-resume" disabled={busy} onClick={() => act("resume")}>Continue</Button> : null}
            {state !== "COMPLETED" && state !== "CANCELLED" ? (sure
              ? <><span className="text-sm">Cancel for good?</span><Button data-testid="campaign-cancel-yes" disabled={busy} onClick={() => act("cancel")}>Yes, cancel</Button><Button onClick={() => setSure(false)}>Keep it</Button></>
              : <Button data-testid="campaign-cancel" disabled={busy} onClick={() => setSure(true)}>Cancel</Button>) : null}
          </div>
          {problem ? <StateNotice tone="negative" title="Not done" role="alert">{problem}</StateNotice> : null}
        </div>
      </Panel>

      <Panel title="What these counts mean" description="They are different things. None of them is a proof that a strategy works.">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4" data-testid="campaign-classes">
          <Metric label="Parameter configurations" value={formatCount(counts.settings)} hint="Rules with their numbers" />
          <Metric label="Fast screening evaluations" value={formatCount(campaign.evaluations)} hint="Quick calculation of each on each test history" />
          <Metric label="Passed the fast screen" value={formatCount(campaign.passed_screen)} hint="Enough trades, a gain after costs and more than holding" />
          <Metric label="Rejected" value={formatCount(done - campaign.passed_screen)} hint="Failed the screen" />
          <Metric label="Exact backtests" value={formatCount((campaign.report?.exact_checks.checked ?? 0) + campaign.verifications.length)} hint="Repeated with the exact engine" />
          <Metric label="Beyond luck in the campaign test" value={luck ? formatCount(luck.beyond_luck) : "Not tested"} hint={luck ? "This test is not calibrated: read it as a warning sign only" : "No luck test in this campaign"} />
          <Metric label="Independently validated" value="0" hint="No later, unseen period was tested" />
          <Metric label="Statistically accepted" value="0" hint="A campaign cannot accept a strategy" />
          <Metric label="Research-only candidates" value="0" hint="A campaign never makes one" />
        </div>
        {campaign.register?.length ? (
          <ul className="ui m-0 mt-3 pl-5 text-sm text-fg-muted" data-testid="campaign-register">{campaign.register.map((item) => (
            <li key={`${item.market}-${item.start}-${item.stop}`}><span translate="no">{item.market} {item.start.slice(0, 10)} – {item.stop.slice(0, 10)}</span>: {STANDING_NAMES[item.standing] ?? item.standing}. {`Earlier experiments: ${item.experiments}.`}</li>))}</ul>
        ) : null}
        {campaign.report ? (
          <div className="mt-3 grid gap-1 text-sm text-fg-muted">
            <p className="ui m-0">{`The exact engine agreed with ${campaign.report.exact_checks.agree} of ${campaign.report.exact_checks.checked} results it repeated at the end.`}</p>
            <ul className="ui m-0 pl-5">{Object.entries(campaign.report.rejections).map(([reason, count]) => (
              <li key={reason}>{REJECTION_NAMES[reason] ?? reason}: {formatCount(count)} ({formatShare(campaign.evaluations ? (count / campaign.evaluations).toFixed(6) : "0", 1)})</li>))}</ul>
          </div>
        ) : null}
      </Panel>

      {done > 0 ? <CampaignResults campaign={campaign} onChecked={refresh} /> : <StateNotice title="No result yet">Results appear with the first finished part.</StateNotice>}

      <Panel title="Export the evidence">
        <ul className="ui m-0 grid gap-1 pl-5 text-sm">
          <li><a href={`/api/research-campaigns?view=export&campaign=${key}&what=settings`} download data-testid="export-settings">Every evaluated configuration, one per line</a></li>
          {state === "COMPLETED" ? <li><a href={`/api/research-campaigns?view=export&campaign=${key}&what=report`} download data-testid="export-report">The report of the campaign, which the page Results can import</a></li> : null}
          <li><a href={`/api/research-campaigns?view=export&campaign=${key}&what=declaration`} download data-testid="export-declaration">The campaign declaration, which the command line reads</a></li>
        </ul>
        <TechnicalDetails className="mt-3"><p className="m-0 break-all text-xs">Campaign {key}.</p></TechnicalDetails>
      </Panel>
    </div>
  );
}
