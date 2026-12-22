import React from "react";
import Link from "next/link";
import type { CandidatePaperEvidence, TerminalCandidate, TerminalValidation } from "../../lib/data-access";
import { codeWords } from "../../lib/status-language";
import { reasonText } from "../../lib/research-reasons";
import { Facts, Missing, RecordSection, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { buttonClass } from "../../components/ui/button";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { countWords, Decisions, ReasonList, ShortId, State, stateWords } from "./evidence-words";
import { absentEvidenceText, economicsRows, policySummary, RETURN_UNIT_LABEL, sensitivityLabel, sizingReasons, sizingText, targetText } from "./paper-economics";
import { candidateHref, reviewHref, strategyLabHref, type CompareSelection } from "./terminal-address";

/** Blockers with this prefix wait on the owner; everything else is evidence that does not exist yet. */
const OWNER_PREFIX = "BLOCKED_OWNER_DECISION_";

function ExitRules({ exit }: { exit: TerminalCandidate["exit_criteria"] }) {
  return (
    <>
      <State code={exit.status} />
      {exit.status === "AUTHORIZED" ? <div className="text-xs text-fg-muted">by {exit.authorized_by}, {exit.authorized_on}</div> : null}
      {exit.status === "DRAFT" ? <div className="text-xs text-fg-muted">{exit.unresolved.length} values missing</div> : null}
      {exit.status === "REFUSED" ? <ReasonList codes={exit.refusals} /> : null}
    </>
  );
}

/** Every candidate and how far it has come. An assessment from stored records, never a decision. */
export function CandidateList({ candidates, unavailable, validation, validationUnavailable, selection }: {
  candidates?: TerminalCandidate[]; unavailable: string; validation?: TerminalValidation; validationUnavailable: string; selection: CompareSelection;
}) {
  return (
    <>
      <RecordSection level={2} id="candidate-readiness" title="Candidates" description="Variants confirmed by an exact recalculation, or recorded in a later test. Open one to see what it still lacks, its paper risk and its paper result.">
        {!candidates ? <StateNotice title="The candidates could not be read" tone="warning">{unavailable}</StateNotice>
          : !candidates.length ? (
            <StateNotice title="There is no candidate yet">
              A candidate appears here once a study&rsquo;s chosen variants are recalculated exactly. <Link href="/terminal?view=steps">See the next steps</Link>.
            </StateNotice>
          ) : (
            <DataTable caption="Candidates" captionHidden ariaLabel="Candidate readiness" className="mb-0">
              <thead><tr><th scope="col">Candidate</th><th scope="col">Stage</th><th scope="col">Waits on the owner for</th><th scope="col">Rules to leave the paper test</th><th scope="col">Costs</th></tr></thead>
              <tbody>
                {candidates.map((item) => (
                  <tr key={`${item.links.study_id}-${item.links.trial_id}`} data-candidate={item.links.trial_id}>
                    <th scope="row"><Link href={candidateHref(item.links.study_id, item.links.trial_id, selection)}>{item.links.study_label}</Link><div className="text-xs font-normal text-fg-muted">Variant <ShortId value={item.links.trial_id} /></div></th>
                    <td><State code={item.readiness.stage} /></td>
                    <td><Decisions gates={item.readiness.owner_gates} /></td>
                    <td><ExitRules exit={item.exit_criteria} /></td>
                    <td><State code={item.economics} /></td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
      </RecordSection>

      <RecordSection level={2} id="validation" title="Results on unseen data" description="Recent prices are kept aside and used once. Opening them needs a written plan that the owner authorizes.">
        {!validation ? <StateNotice title="The results could not be read" tone="warning">{validationUnavailable}</StateNotice> : (
          <div className="flex flex-col gap-3">
            <Facts items={[
              { label: "Unseen data", value: validation.cycle.holdout_state === "UNOPENED" ? "Not opened" : "Opened" },
              { label: "It starts", value: <When value={validation.cycle.holdout_start} dateOnly /> },
              { label: "It ends (exclusive)", value: <When value={validation.cycle.holdout_end_exclusive} missing="Not decided" /> },
              { label: "Test plans", value: countWords(validation.cycle.preregistrations) ?? "None yet" },
              { label: "Validated candidates", value: validation.cycle.validated ? "Yes" : "None" },
              { label: "Round", value: validation.cycle.cycle_id },
            ]} />
            {validation.candidates.length ? (
              <DataTable caption="Results on unseen data" captionHidden ariaLabel="Results on unseen data" className="mb-0">
                <thead><tr><th scope="col">Candidate</th><th scope="col">Result</th><th scope="col">Why</th><th scope="col">Recorded</th></tr></thead>
                <tbody>
                  {validation.candidates.map((item) => (
                    <tr key={`${item.study_id}-${item.trial_id}-${item.recorded_at}`}>
                      <th scope="row"><Link href={candidateHref(item.study_id, item.trial_id, selection)}>{item.study_label}</Link><div className="text-xs font-normal text-fg-muted">Variant <ShortId value={item.trial_id} /></div></th>
                      <td><State code={item.label} /></td>
                      <td>{item.reasons.length ? <ReasonList codes={item.reasons} /> : <Missing />}</td>
                      <td><When value={item.recorded_at} /></td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
            ) : <p className="ui m-0 text-fg-muted">No candidate has been tested on it yet.</p>}
          </div>
        )}
      </RecordSection>
    </>
  );
}

/** What one candidate still lacks, split into the owner's decisions and evidence that does not exist yet. */
function MissingSection({ item }: { item: TerminalCandidate }) {
  const owner = item.readiness.blockers.filter((blocker) => blocker.startsWith(OWNER_PREFIX));
  const evidence = item.readiness.blockers.filter((blocker) => !blocker.startsWith(OWNER_PREFIX));
  const inputs = Object.entries(item.exit_criteria.evidence_inputs);
  return (
    <RecordSection title="What is still missing">
      <div className="grid gap-x-8 gap-y-4 md:grid-cols-2">
        <div><h4 className="ui m-0 mb-1.5 text-sm font-medium">Decisions by the owner ({owner.length})</h4><ReasonList codes={owner} empty="None." /></div>
        <div><h4 className="ui m-0 mb-1.5 text-sm font-medium">Evidence ({evidence.length})</h4><ReasonList codes={evidence} empty="None." /></div>
      </div>
      {item.evidence_not_loaded.length ? (
        <p className="ui m-0 mt-3 text-xs text-fg-muted">Not checked on this page, so it stays listed as missing: {item.evidence_not_loaded.map((name) => codeWords(name).toLowerCase()).join(", ")}.</p>
      ) : null}
      <h4 className="ui m-0 mb-1.5 mt-4 text-sm font-medium">Leaving the paper test</h4>
      <div className="flex flex-col gap-1.5">
        <ExitRules exit={item.exit_criteria} />
        {inputs.length ? <p className="ui m-0 text-xs text-fg-muted">Checked: {inputs.map(([name, state]) => `${codeWords(name).toLowerCase()} (${stateWords(state).toLowerCase()})`).join(", ")}.</p> : null}
        {item.exit_criteria.status !== "REFUSED" && item.exit_criteria.refusals.length ? <ReasonList codes={item.exit_criteria.refusals} /> : null}
      </div>
    </RecordSection>
  );
}

/** A limit's own states. PASS and FAIL mean something else for a replay comparison. */
const LIMIT_WORDS: Record<string, string> = {
  PASS: "Passed", FAIL: "Failed", NOT_EVALUATED: "Not checked", NOT_REQUIRED_RISK_REDUCING: "Not needed, the signal lowers risk",
  EVIDENCE_ONLY: "Recorded only, no limit",
};

/** Risk of the candidate's recorded paper target under its linked account. Sizing appears only when allowed. */
export function RiskDetail({ item }: { item: CandidatePaperEvidence }) {
  const risk = item.risk;
  const policy = policySummary(risk.current_policy);
  const short = item.trial_id.slice(0, 8);
  if (risk.status === "NOT_LOADED") return <section aria-label={`Paper risk ${short}`} data-paper-risk={item.trial_id}><ReasonList codes={risk.reasons} empty="No risk check is stored for this candidate." /></section>;
  const reasons = [...new Set([...risk.reasons, ...sizingReasons(risk)])];
  const policyReasons = policy.reasons.filter((code) => !reasons.includes(code));
  return (
    <section aria-label={`Paper risk ${short}`} data-paper-risk={item.trial_id} className="flex flex-col gap-3">
      <Facts items={[
        { label: "Risk check", value: <State code={risk.status} /> },
        { label: "Account", value: risk.account_id ?? <Missing>None linked</Missing> },
        { label: "Account rules", value: <State code={policy.status} /> },
        { label: "Signal checked", value: <>{targetText(risk)}{risk.requested_target ? <>, <When value={risk.requested_target.decided_at} /></> : null}</> },
        { label: "Size", value: sizingText(risk) },
        { label: "May place orders", value: "No" },
      ]} />
      {reasons.length ? <ReasonList codes={reasons} /> : null}
      {policyReasons.length ? <div><h4 className="ui m-0 mb-1.5 text-sm font-medium">Why the account rules are not complete</h4><ReasonList codes={policyReasons} /></div> : null}
      {risk.controls.length ? (
        <DataTable caption="Limits checked, from the account's stored rules" ariaLabel={`Risk limits ${short}`} className="mb-0">
          <thead><tr><th scope="col">Limit</th><th scope="col">State</th><th scope="col">Reason</th></tr></thead>
          <tbody>
            {risk.controls.map((control) => (
              <tr key={control.control}><th scope="row" title={control.control}>{codeWords(control.control)}</th><td><State code={control.status} label={LIMIT_WORDS[control.status]} /></td><td>{control.reason ? <span title={control.reason}>{reasonText(control.reason)}</span> : <Missing>None</Missing>}</td></tr>
            ))}
          </tbody>
        </DataTable>
      ) : null}
    </section>
  );
}

/** Paper economics by part: each with its own state, figure and reasons. Figures are returns per unit traded. */
function EconomicsDetail({ item }: { item: CandidatePaperEvidence }) {
  const economics = item.economics;
  const short = item.trial_id.slice(0, 8);
  if (economics.status === "NOT_LOADED") return <section aria-label={`Paper economics ${short}`} data-paper-economics={item.trial_id}><ReasonList codes={economics.reasons} empty="No paper result is stored for this candidate." /></section>;
  return (
    <section aria-label={`Paper economics ${short}`} data-paper-economics={item.trial_id} className="flex flex-col gap-3">
      <DataTable caption={`Result by part (${RETURN_UNIT_LABEL}, not money)`} ariaLabel={`Paper result by part ${short}`} className="mb-0">
        <thead><tr><th scope="col">Part</th><th scope="col">State</th><th scope="col">Figure</th><th scope="col">Why</th></tr></thead>
        <tbody>
          {economicsRows(economics).map((row) => (
            <tr key={row.component} data-economics-component={row.component}>
              <th scope="row">{row.component}</th><td><State code={row.status} /></td><td className="num">{row.figure}</td>
              <td>{row.reasons.length ? <ReasonList codes={row.reasons} /> : <Missing>None</Missing>}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      {economics.price_resolution ? (
        <div data-price-resolution={economics.price_resolution.status}>
          <TechnicalDetails summary={`Public trade price used as a reference: ${economics.price_resolution.status === "AVAILABLE" ? "available" : "not available"} (not a venue settlement price)`}>
            <p className="ui m-0">The price is checked against the platform&rsquo;s own sealed recording. It is never used to charge funding or to calculate the net result.</p>
            {economics.price_resolution.reasons.length ? <ReasonList codes={economics.price_resolution.reasons} /> : null}
            <pre className="scroll-thin mt-2 max-h-72 overflow-auto text-2xs" tabIndex={0}>{JSON.stringify(economics.price_resolution, null, 2)}</pre>
          </TechnicalDetails>
        </div>
      ) : null}
      {economics.sensitivity_rows.length ? (
        <div>
          <h4 className="ui m-0 mb-1.5 text-sm font-medium">Assumed slippage, not approved and never in the net result</h4>
          <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4">{economics.sensitivity_rows.map((row) => <li key={row.name} className="ui" title={row.source}>{sensitivityLabel(row)}</li>)}</ul>
        </div>
      ) : null}
    </section>
  );
}

/** One stored record beside the paper result: its own verdict and instants, or why there is none. */
function StoredRecord({ name, title, record, codes, note }: {
  name: string; title: string; record: CandidatePaperEvidence["parity"] | CandidatePaperEvidence["funding"]; codes: string[]; note?: string;
}) {
  const absent = absentEvidenceText(record);
  // "Nothing stored" is already said above; a stored row's other reasons are listed.
  const reasons = codes.filter((code) => !code.startsWith("NO_STORED_"));
  return (
    <div data-stored-evidence={name}>
      <h4 className="ui m-0 mb-1.5 text-sm font-medium">{title}</h4>
      <State code={record.status} />
      <p className="ui m-0 mt-1 text-xs text-fg-muted">
        {absent ?? <>As of <When value={record.evidence_as_of} />, recorded <When value={record.recorded_at} />.{record.window_start || record.window_end ? <> Covers <When value={record.window_start} /> to <When value={record.window_end} />.</> : null}</>}
        {note ? ` ${note}` : null}
      </p>
      {reasons.length ? <div className="mt-2"><ReasonList codes={reasons} /></div> : null}
    </div>
  );
}

function PaperSection({ item }: { item: CandidatePaperEvidence }) {
  const { parity, funding } = item;
  return (
    <div className="flex flex-col gap-4">
      <EconomicsDetail item={item} />
      <div className="grid gap-x-8 gap-y-4 md:grid-cols-2">
        <StoredRecord name="parity" title="Paper trades against a replay" record={parity} codes={parity.reasons} />
        <StoredRecord name="funding" title="Funding" record={funding} note="No funding charge is calculated."
          codes={[...new Set([...funding.reasons, ...funding.completeness_blockers, ...funding.economic_blockers])]} />
      </div>
    </div>
  );
}

function Chain({ candidate, item }: { candidate?: TerminalCandidate; item?: CandidatePaperEvidence }) {
  const links = candidate?.links;
  const rows: [string, React.ReactNode][] = [
    ["Study", item?.study_id ?? links?.study_id],
    ["Variant", item?.trial_id ?? links?.trial_id],
    ["Round", item?.cycle_id ?? links?.cycle_id],
    ["Study content", item?.study_content_hash],
    ["Variant content", item?.trial_content_hash],
    ["Exact recalculation", links?.rerun_hash],
    ...(links?.walk_forward ?? []).map((walk): [string, React.ReactNode] => ["Retest", `${walk.report_hash} (chosen in ${walk.folds_selecting_trial} of ${walk.fold_count} periods)`]),
    ["Test plan", links?.preregistration_hash ? `${links.preregistration_hash} (${stateWords(links.preregistration_status ?? "NOT_RECORDED").toLowerCase()})` : undefined],
    ["Unseen data opened for it", links ? links.holdout_opened_for_this_preregistration ? "Yes" : "No" : undefined],
    ["Result on unseen data", links?.validation_hash],
    ["Rules to leave the paper test", links?.criteria_hash],
    ["Readiness record", candidate?.readiness.assessment_hash],
    ["Replay comparison", item?.parity.report_hash],
    ["Funding record", item?.funding.evidence_hash],
    ["Paper result record", item?.economics.economics_hash],
    ["Risk record", item?.risk.assessment_hash],
    ["Claims", [item?.claim, candidate?.readiness.claim, candidate?.exit_criteria.account_activation, item?.validated_claim ?? candidate?.validated_claim].filter(Boolean).join(", ")],
  ];
  return (
    <TechnicalDetails summary="Identities">
      <dl className="ui m-0 grid gap-1.5">
        {rows.map(([label, value], index) => (
          <div key={`${label}-${index}`} className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">{label}:</dt><dd className="ui m-0 min-w-0 break-all">{value ? <code>{value}</code> : <Missing />}</dd></div>
        ))}
      </dl>
    </TechnicalDetails>
  );
}

/** One candidate, from what it still lacks to its paper risk and result. */
export function CandidateDetail({ item, unavailable, candidate, candidatesUnavailable, studyId, trialId, selection }: {
  item?: CandidatePaperEvidence; unavailable?: string; candidate?: TerminalCandidate; candidatesUnavailable?: string; studyId: string; trialId: string; selection: CompareSelection;
}) {
  const title = candidate?.links.study_label ?? item?.symbol ?? "Variant under review";
  const rest: CompareSelection = { ...selection, paperStudy: undefined, paperTrial: undefined };
  const live = item?.parity.live_side;
  return (
    <article id="opportunity-detail" aria-label="Selected candidate" className="ui flex scroll-mt-16 flex-col gap-6">
      <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 max-w-[80ch] flex-1 basis-72">
          <h2 className="ui m-0 text-lg font-semibold text-fg">{title}</h2>
          <p className="ui m-0 mt-1 text-sm text-fg-muted">Variant <ShortId value={trialId} />. A recorded candidate is not a recommendation and is not validated.</p>
        </div>
        <nav aria-label="Candidate links" className="flex flex-wrap gap-2">
          <Link href={reviewHref("candidates", rest)} className={buttonClass({ size: "sm" })}>All candidates</Link>
          {selection.studies.length ? <Link href={reviewHref("compare", selection, "#compare")} className={buttonClass({ size: "sm" })}>Back to comparison</Link> : null}
          <Link href={strategyLabHref(studyId, trialId, selection)} className={buttonClass({ size: "sm" })}>Results in the lab</Link>
        </nav>
      </header>
      {candidate ? (
        <Facts items={[
          { label: "Stage", value: <State code={candidate.readiness.stage} /> },
          { label: "Instrument", value: item?.symbol ?? <Missing /> },
          { label: "Costs", value: <State code={candidate.economics} /> },
          { label: "Signals recorded", value: live?.live_signals_recorded ?? <Missing>Could not be read</Missing> },
          { label: "Paper trades", value: live?.paper_fills_in_cycle ?? <Missing>Could not be read</Missing> },
          { label: "Checked", value: <When value={item?.as_of ?? candidate.as_of} /> },
        ]} />
      ) : candidatesUnavailable ? <StateNotice title="The candidate's stage could not be read" tone="warning">{candidatesUnavailable}</StateNotice> : (
        <StateNotice title="This variant is not in the list of candidates">
          A variant becomes a candidate once its study&rsquo;s chosen variants are recalculated exactly. <Link href="/terminal?view=steps">See the next steps</Link>.
        </StateNotice>
      )}
      {candidate ? <MissingSection item={candidate} /> : null}
      {item ? (
        <>
          <RecordSection id="selected-risk" title="Risk on paper" description="Checks the candidate's latest recorded signal against the rules of its account. Nothing here places an order.">
            <RiskDetail item={item} />
          </RecordSection>
          <RecordSection id="selected-paper" title="Result on paper" description="From simulated trades only. Closed trades and open positions are kept apart.">
            <PaperSection item={item} />
          </RecordSection>
        </>
      ) : <StateNotice title="Risk and paper result could not be read" tone="warning">{unavailable} No risk or price is assumed.</StateNotice>}
      <Chain candidate={candidate} item={item} />
    </article>
  );
}

