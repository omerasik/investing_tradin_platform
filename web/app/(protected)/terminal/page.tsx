import React from "react";
import {
  getCaptureAvailability, getChartSeriesCatalog, getStrategyLabStudies, getStrategyLabStudy, getTerminalAccounts, getTerminalActivation,
  getTerminalCandidates, getTerminalCommands, getTerminalComparison, getTerminalIncubation, getTerminalOverview, getTerminalPaperAccount,
  getTerminalPaperEvidence, getTerminalReruns, getTerminalSignals, getTerminalValidation, getTerminalWalkForward, getWorkspaceContext,
  unreadText, type WorkspaceContext,
} from "../../lib/data-access";
import type { EvidenceResult } from "../../operator-contracts";
import { RecordSection, RecordTabs } from "../../components/browse";
import { StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { CandidateDetail, CandidateList } from "./candidates-view";
import { CommandsView } from "./commands-view";
import { ChartHint, CompareForm, ComparisonResult, MarketFilter, RerunSection, resultKeys, RetestSection } from "./compare-view";
import { NextStepsView } from "./next-steps-view";
import { PaperView } from "./paper-view";
import {
  compareSelection, matchesSymbol, MAX_STUDY_OFFSET, reviewHref, STUDY_PAGE_LIMIT, viewOf, VIEWS,
  type CompareSelection, type TerminalParams, type View,
} from "./terminal-address";

export const dynamic = "force-dynamic";

const VIEW_LABELS: Record<View, string> = { steps: "Next steps", compare: "Compare", candidates: "Candidates", paper: "Paper", commands: "Commands" };

function valueOf<T>(result: EvidenceResult<T>): T | undefined {
  return result.state === "AVAILABLE" ? result.value : undefined;
}

async function stepsView(ctx: WorkspaceContext) {
  const [activation, overview] = await Promise.all([getTerminalActivation(ctx), getTerminalOverview(ctx)]);
  return <NextStepsView readiness={valueOf(activation)} readinessUnavailable={unreadText(activation)} overview={valueOf(overview)} overviewUnavailable={unreadText(overview)} />;
}

async function compareView(ctx: WorkspaceContext, selection: CompareSelection, badOffset: boolean) {
  const symbol = selection.symbol;
  // Every chosen study is checked against its stored catalogue binding, also when it is on another page. Never by its name.
  const [studiesResult, reruns, walkForward, charts, chosen] = await Promise.all([
    getStrategyLabStudies(ctx, { instrument: symbol, limit: STUDY_PAGE_LIMIT, offset: selection.studyOffset }),
    getTerminalReruns(ctx), getTerminalWalkForward(ctx),
    symbol || selection.series ? getChartSeriesCatalog(ctx) : undefined,
    symbol ? Promise.all(selection.studies.map((id) => getStrategyLabStudy(ctx, id))) : [],
  ]);
  const excluded = symbol ? selection.studies.filter((_, index) => {
    const read = chosen[index];
    return read.state !== "AVAILABLE" || !matchesSymbol(read.value.summary, symbol);
  }) : [];
  const kept: CompareSelection = { ...selection, studies: selection.studies.filter((id) => !excluded.includes(id)) };
  const comparison = kept.studies.length ? await getTerminalComparison(ctx, kept.studies, kept.sort) : undefined;
  const compared = comparison && valueOf(comparison);
  const page = valueOf(studiesResult);
  const studies = page?.state === "AVAILABLE" ? page : undefined;
  return (
    <>
      <RecordSection level={2} id="compare" title="Compare candidates" description="Candidates of the studies you pick, side by side, from recorded results only. There is no composite score and no default ranking.">
        <div className="flex flex-col gap-4">
          <MarketFilter symbol={symbol} view="compare" />
          <ChartHint charts={charts && valueOf(charts)?.items} symbol={symbol} selection={kept} />
          {symbol && studies && !studies.facets.instrument_catalogue ? <StateNotice title="Studies cannot be matched to an instrument" tone="warning">There is no catalogue of price histories, so no study is linked to {symbol}. A study is never matched by its name.</StateNotice> : null}
          {badOffset ? <StateNotice title="That study page does not exist" tone="warning">The first page is shown. Pages start at most at study {MAX_STUDY_OFFSET}.</StateNotice> : null}
          {excluded.length ? <StateNotice title={`${excluded.length} chosen ${excluded.length === 1 ? "study was" : "studies were"} left out`} tone="warning">Their recorded instrument is not {symbol}, or could not be read. Choose all instruments to compare them.</StateNotice> : null}
          <CompareForm studies={studies?.items ?? []} page={studies?.page} selection={kept} metrics={resultKeys(compared?.comparison.rows ?? [], kept.metric)}
            empty={!studies ? <StateNotice title="The studies could not be read" tone="warning">{studiesResult.state === "AVAILABLE" ? "The strategy lab is unavailable." : unreadText(studiesResult)}</StateNotice>
              : studies.page.offset ? <StateNotice title="This page is past the last study">Go back to an earlier page. Your choices are kept.</StateNotice>
                : <StateNotice title={symbol ? `No study for ${symbol}` : "No study is recorded yet"}>{symbol ? "Choose another instrument." : "A study appears here once a strategy has been tested with many settings."}</StateNotice>} />
          <ComparisonResult comparison={compared} unavailable={comparison ? unreadText(comparison) : undefined} selection={kept} studies={studies?.items} />
        </div>
      </RecordSection>
      <RerunSection reruns={valueOf(reruns)} unavailable={unreadText(reruns)} selection={kept} />
      <RetestSection reports={valueOf(walkForward)} unavailable={unreadText(walkForward)} />
    </>
  );
}

async function candidatesView(ctx: WorkspaceContext, selection: CompareSelection) {
  const { paperStudy: studyId, paperTrial: trialId, symbol } = selection;
  if (!studyId || !trialId) {
    const [candidates, validation] = await Promise.all([getTerminalCandidates(ctx), getTerminalValidation(ctx)]);
    return <CandidateList candidates={valueOf(candidates)} unavailable={unreadText(candidates)} validation={valueOf(validation)} validationUnavailable={unreadText(validation)} selection={selection} />;
  }
  const [candidates, evidence] = await Promise.all([getTerminalCandidates(ctx), getTerminalPaperEvidence(ctx, studyId, trialId)]);
  const item = valueOf(evidence);
  if (item && symbol && item.symbol !== symbol) {
    return (
      <StateNotice title={`This candidate is not recorded for ${symbol}`} tone="warning">
        Its evidence is not shown under another instrument. <a href={reviewHref("compare", { ...selection, paperStudy: undefined, paperTrial: undefined })}>Choose a candidate from the comparison</a>.
      </StateNotice>
    );
  }
  const candidate = valueOf(candidates)?.find((entry) => entry.links.study_id === studyId && entry.links.trial_id === trialId);
  return <CandidateDetail item={item} unavailable={evidence.state === "AVAILABLE" ? undefined : unreadText(evidence)} candidate={candidate} candidatesUnavailable={candidates.state === "AVAILABLE" ? undefined : unreadText(candidates)} studyId={studyId} trialId={trialId} selection={selection} />;
}

async function paperView(ctx: WorkspaceContext, selection: CompareSelection) {
  const [overview, capture, signals, incubation, accounts] = await Promise.all([
    getTerminalOverview(ctx), getCaptureAvailability(ctx), getTerminalSignals(ctx, selection.symbol), getTerminalIncubation(ctx), getTerminalAccounts(ctx),
  ]);
  // Every registered account: the read restates how its rules resolve and the risk check of each recorded signal.
  const reads = await Promise.all((valueOf(accounts) ?? []).map((account) => getTerminalPaperAccount(ctx, account.account_id)));
  return (
    <PaperView overview={valueOf(overview)} overviewUnavailable={unreadText(overview)} capture={capture} signals={valueOf(signals)} signalsUnavailable={unreadText(signals)}
      incubation={valueOf(incubation)} incubationUnavailable={unreadText(incubation)} accounts={valueOf(accounts)} accountsUnavailable={unreadText(accounts)}
      reads={reads} symbol={selection.symbol} selection={selection} />
  );
}

async function commandsView(ctx: WorkspaceContext) {
  const readOnly = process.env.TRADE_PLATFORM_LITE === "1";
  const [activation, commands, studies] = await Promise.all([
    getTerminalActivation(ctx), getTerminalCommands(ctx), readOnly ? undefined : getStrategyLabStudies(ctx, { limit: STUDY_PAGE_LIMIT, offset: 0 }),
  ]);
  return <CommandsView readOnly={readOnly} readiness={valueOf(activation)} commands={valueOf(commands)} commandsUnavailable={unreadText(commands)} studies={(studies && valueOf(studies)?.items) ?? []} />;
}

/**
 * Candidate review: which studied ideas are worth a paper test, and what is still missing. Five parts,
 * each reading only what it shows. Nothing here opens unseen data, sizes a position or places an order.
 */
export default async function CandidateReviewPage({ searchParams }: { searchParams?: Promise<TerminalParams> }) {
  const raw = (await searchParams) ?? {};
  const selection = compareSelection(raw);
  const view = viewOf(raw, selection);
  const offset = Array.isArray(raw.study_offset) ? raw.study_offset[0] : raw.study_offset;
  const badOffset = offset !== undefined && (!/^\d{1,5}$/.test(offset) || Number(offset) > MAX_STUDY_OFFSET);
  const ctx = await getWorkspaceContext();
  const content = view === "steps" ? await stepsView(ctx)
    : view === "compare" ? await compareView(ctx, selection, badOffset)
      : view === "candidates" ? await candidatesView(ctx, selection)
        : view === "paper" ? await paperView(ctx, selection) : await commandsView(ctx);
  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Candidate review" subtitle="From a tested idea to a paper test: what is ready, what is missing and what only the owner can decide. No real money is involved." />
      <div className="ui flex min-w-0 flex-col gap-7 rounded-lg border border-line bg-surface px-5 py-5">
        <RecordTabs label="Candidate review parts" items={VIEWS.map((item) => ({ text: VIEW_LABELS[item], active: item === view, href: reviewHref(item, selection) }))} />
        {content}
      </div>
    </div>
  );
}
