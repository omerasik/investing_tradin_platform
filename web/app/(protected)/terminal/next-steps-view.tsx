import React from "react";
import Link from "next/link";
import type { ActivationReadiness, ReadinessAnswer, TerminalOverview } from "../../lib/data-access";
import { codeWords } from "../../lib/status-language";
import { Facts, Missing, RecordSection, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { countWords, Decision, Decisions, ReasonList, State } from "./evidence-words";

/**
 * Next steps: the way from a studied idea to a paper test, and what each step waits on. The server answers
 * every question from recorded evidence; this page explains the answers and never makes one up.
 */
const STEPS: Record<ReadinessAnswer["key"], { title: string; text: string }> = {
  research_run: { title: "Test a strategy with many settings", text: "A fast search over past prices shows which ideas deserve a closer look." },
  candidate_freeze: { title: "Choose the candidates", text: "The best variants are fixed by a rule, so they cannot be swapped after seeing later results." },
  decimal_rerun: { title: "Recalculate them exactly", text: "The chosen variants are computed again in exact decimal arithmetic." },
  holdout_open: { title: "Test them on unseen data", text: "Recent prices kept aside are used once, under rules written down before." },
  research_watch: { title: "Watch their signals", text: "New prices are followed and signals recorded. No trade is made, not even on paper." },
  paper_incubation: { title: "Try them on paper", text: "Candidates that passed are followed with simulated trades only." },
};

function stepState(answer: ReadinessAnswer): React.ReactNode {
  if (answer.status === "BLOCKED" && answer.reasons.length > 0 && answer.reasons.every((reason) => reason.startsWith("NOTHING_PENDING_"))) return <State code={answer.status} label="Nothing to do" />;
  if (answer.status === "BLOCKED" && answer.owner_gates.length) return <State code={answer.status} label="Owner decision needed" />;
  return <State code={answer.status} />;
}

function StepRow({ answer, number }: { answer: ReadinessAnswer; number: number }) {
  const step = STEPS[answer.key] ?? { title: answer.question, text: "" };
  return (
    <li data-readiness={answer.key} data-status={answer.status} className="ui grid gap-x-5 gap-y-2 px-4 py-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="flex min-w-0 gap-3">
        <span aria-hidden="true" className="num mt-0.5 w-4 shrink-0 text-sm text-fg-subtle">{number}</span>
        <div className="min-w-0">
          <h3 className="ui m-0 text-sm font-semibold text-fg">{step.title}</h3>
          <p className="ui m-0 mt-0.5 text-xs text-fg-muted">{step.text}</p>
          <div className="mt-2">{stepState(answer)}</div>
        </div>
      </div>
      <div className="flex min-w-0 flex-col gap-2 pl-7 text-sm lg:pl-0">
        {answer.status === "READY" ? <p className="ui m-0 text-fg-muted">Nothing is missing. <Link href="/terminal?view=commands">Start it from Commands</Link>.</p> : <ReasonList codes={[...new Set(answer.reasons)]} />}
        {answer.owner_gates.length ? <p className="ui m-0 text-fg-muted">Waits on: <Decisions gates={answer.owner_gates} /></p> : null}
        <TechnicalDetails summary="Details" className="-ml-3 border-transparent bg-transparent">
          <p className="ui m-0">{answer.question} {answer.next_action}</p>
          {answer.subjects.length ? (
            <DataTable caption="Items checked" ariaLabel={`${step.title}: items checked`} className="my-3">
              <thead><tr><th scope="col">Item</th><th scope="col">State</th><th scope="col">Missing</th></tr></thead>
              <tbody>
                {answer.subjects.map((subject) => (
                  <tr key={`${subject.subject}-${JSON.stringify(subject.identities)}`}>
                    <th scope="row" title={JSON.stringify(subject.identities)}>{subject.subject}</th>
                    <td><State code={subject.status} /></td>
                    <td>{subject.reasons.length ? <ReasonList codes={subject.reasons} /> : <Missing>Nothing</Missing>}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          ) : null}
          <dl className="ui m-0 mt-2 grid gap-1 text-xs">
            {[...Object.entries(answer.identities), ...Object.entries(answer.evidence)].map(([key, value]) => (
              <div key={key} className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">{codeWords(key)}:</dt><dd className="ui m-0 min-w-0"><code className="break-all">{typeof value === "string" ? value : JSON.stringify(value)}</code></dd></div>
            ))}
            {answer.reasons.length ? <div className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">Reason codes:</dt><dd className="ui m-0 min-w-0"><code className="break-all">{answer.reasons.join(", ")}</code></dd></div> : null}
          </dl>
        </TechnicalDetails>
      </div>
    </li>
  );
}

export function NextStepsView({ readiness, readinessUnavailable, overview, overviewUnavailable }: {
  readiness?: ActivationReadiness; readinessUnavailable: string; overview?: TerminalOverview; overviewUnavailable: string;
}) {
  return (
    <>
      {overview ? (
        <Facts items={[
          { label: "Studies finished", value: `${overview.finished_studies} of ${overview.studies}` },
          { label: "Exact recalculations", value: countWords(overview.reruns) ?? "None yet" },
          { label: "Unseen data", value: overview.cycle.holdout_state === "UNOPENED" ? <>Not opened, starts <When value={overview.cycle.holdout_start} dateOnly /></> : <>Opened <When value={overview.cycle.opened_at} dateOnly /></> },
          { label: "Candidates tested on it", value: countWords(overview.candidate_states) ?? "None yet" },
          { label: "Latest signal", value: overview.latest_signal_at ? <When value={overview.latest_signal_at} /> : "None yet" },
          { label: "Validated candidates", value: overview.cycle.validated ? "Yes" : "None" },
        ]} />
      ) : <StateNotice title="The summary could not be read" tone="warning">{overviewUnavailable}</StateNotice>}

      <section aria-label="Activation readiness" id="command-center" className="scroll-mt-16">
        <h2 className="ui m-0 text-base font-semibold text-fg">From an idea to a paper test</h2>
        <p className="ui m-0 mt-0.5 max-w-[80ch] text-xs text-fg-muted">Six steps, in order. Each one shows whether it can run now and what is missing.</p>
        {readiness ? (
          <>
            <ol className="ui m-0 mt-3 list-none divide-y divide-line-subtle rounded-md border border-line-subtle p-0">
              {readiness.answers.map((answer, index) => <StepRow key={answer.key} answer={answer} number={index + 1} />)}
            </ol>
            <p className="ui m-0 mt-2 text-xs text-fg-subtle">Round {readiness.cycle_id}, checked <When value={readiness.generated_at} />. Record <code className="num text-2xs" title={readiness.state_hash}>{readiness.state_hash.slice(0, 12)}</code></p>
          </>
        ) : <StateNotice title="The steps could not be checked" tone="warning" className="mt-3">{readinessUnavailable}</StateNotice>}
      </section>

      {overview ? (
        <RecordSection level={2} title="Decisions only the owner can make" description="The platform never fills these in. Until they are made, the steps that need them stay blocked.">
          <DataTable caption="Owner decisions" captionHidden ariaLabel="Owner decisions" className="mb-3">
            <thead><tr><th scope="col">Decision</th><th scope="col">State</th><th scope="col">What it covers</th><th scope="col">What is recorded</th></tr></thead>
            <tbody>
              {overview.owner_gates.map((gate) => (
                <tr key={gate.gate}><th scope="row"><Decision gate={gate.gate} /></th><td className="min-w-40"><State code={gate.status} /></td><td className="first-letter:uppercase">{gate.topic}</td><td className="first-letter:uppercase">{gate.evidence}</td></tr>
              ))}
            </tbody>
          </DataTable>
          <TechnicalDetails summary="What each recorded label may claim">
            <dl className="ui m-0 flex flex-col gap-2">
              {Object.entries(overview.authority_legend).map(([label, meaning]) => (
                <div key={label}><dt className="ui"><code className="text-xs text-fg">{label}</code></dt><dd className="ui m-0">{meaning}</dd></div>
              ))}
            </dl>
          </TechnicalDetails>
        </RecordSection>
      ) : null}
    </>
  );
}
