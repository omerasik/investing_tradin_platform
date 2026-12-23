import React from "react";
import Link from "next/link";
import type {
  CaptureAvailability, PaperAccountLedger, TerminalAccount, TerminalIncubation, TerminalIncubationCandidate, TerminalOverview, TerminalSignal,
} from "../../lib/data-access";
import { unreadText } from "../../lib/data-access";
import type { EvidenceResult } from "../../operator-contracts";
import { codeWords } from "../../lib/status-language";
import { reasonText } from "../../lib/research-reasons";
import { Facts, Missing, RecordSection, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { StateNotice } from "../../components/ui/panel";
import { Term } from "../../components/ui/tip";
import { countWords, ReasonList, ShortId, State } from "./evidence-words";
import { policySummary, RETURN_UNIT_LABEL, sideText, sizingReasons, sizingText, targetText } from "./paper-economics";
import { MarketFilter } from "./compare-view";
import { candidateHref, type CompareSelection, type TerminalSymbol } from "./terminal-address";

/**
 * Paper: recorded signals, simulated trades and the accounts they would use. Everything here is a
 * simulation. No page of this platform can place an order.
 */
/** The figure and its unit stay apart: these are exact decimals per unit traded, never money. */
function Exact({ value }: { value: string | null | undefined }) {
  return value === null || value === undefined ? <Missing>Not available</Missing> : <span className="num">{value}</span>;
}

function SignalTable({ signals, selection }: { signals: TerminalSignal[]; selection: CompareSelection }) {
  return (
    <DataTable caption="Latest signals" captionHidden ariaLabel="Latest signals" className="mb-0">
      <thead><tr><th scope="col">Decided</th><th scope="col">Instrument</th><th scope="col">Change</th><th scope="col">Why</th><th scope="col">Candidate</th></tr></thead>
      <tbody>
        {signals.map((signal) => (
          <tr key={signal.signal_id} title={`${signal.claim}, ${signal.authority}`}>
            <th scope="row"><When value={signal.decided_at} /></th>
            <td>{signal.symbol}</td>
            <td>From {sideText(signal.target_from)} to {sideText(signal.target_to)}</td>
            <td>{Object.entries(signal.explanation).map(([key, value]) => `${codeWords(key)} ${value}`).join(", ") || <Missing />}</td>
            <td><Link href={candidateHref(signal.study_id, signal.trial_id, selection)}>Review <ShortId value={signal.trial_id} /></Link></td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

function days(item: TerminalIncubationCandidate): React.ReactNode {
  return typeof item.required_days === "number" || /^\d+$/.test(item.required_days)
    ? <span className="num">{item.elapsed_days} of {item.required_days}</span>
    : <><span className="num">{item.elapsed_days}</span><span className="block text-xs text-fg-muted" title={item.required_days}>The owner has not set how many are needed.</span></>;
}

function IncubationTable({ report, selection }: { report: TerminalIncubation["report"]; selection: CompareSelection }) {
  return (
    <DataTable caption={`Results are a ${RETURN_UNIT_LABEL} before costs, not money`} ariaLabel="Paper test results" className="mb-0">
      <thead><tr><th scope="col">Candidate</th><th scope="col">State</th><th scope="col">Trades</th><th scope="col" className="r">Closed</th><th scope="col" className="r">Result</th><th scope="col" className="r">Cost limit, bps</th><th scope="col" className="r">Gaps</th><th scope="col">Days</th></tr></thead>
      <tbody>
        {report.candidates.map((item) => (
          <tr key={`${item.study_id}-${item.trial_id}-${item.symbol}`}>
            <th scope="row"><Link href={candidateHref(item.study_id, item.trial_id, selection)}>{item.symbol}</Link><div className="text-xs font-normal text-fg-muted">Variant <ShortId value={item.trial_id} /></div></th>
            <td><State code={item.state} /></td>
            <td>{countWords(item.fills_by_status) ?? "None"}</td>
            <td className="r num">{item.round_trips.length}</td>
            <td className="r"><Exact value={item.gross_return_sum} /></td>
            <td className="r"><Exact value={item.break_even_cost_bps_per_side} /></td>
            <td className="r num">{item.chain_breaks}</td>
            <td>{days(item)}</td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

/** One account: whether its rules are complete, the risk checks of its signals and its simulated orders. */
export function AccountRecord({ account, read }: { account: TerminalAccount; read: EvidenceResult<PaperAccountLedger> | undefined }) {
  const value = read?.state === "AVAILABLE" ? read.value : undefined;
  const policy = value?.risk ? policySummary(value.risk.current_policy) : undefined;
  const risk = value?.risk;
  const summary = value?.summary;
  return (
    <article data-account-risk={account.account_id} aria-label={account.display_name} className="ui flex flex-col gap-3 px-4 py-4">
      <h3 className="ui m-0 text-sm font-semibold text-fg">{account.display_name}</h3>
      <Facts items={[
        { label: "Kind", value: codeWords(account.kind) },
        { label: "Currency", value: account.base_currency },
        { label: "Rules", value: <State code={policy?.status ?? account.policy_status} /> },
        { label: "Rules recorded", value: <When value={account.recorded_at} dateOnly /> },
      ]} />
      {!value ? <StateNotice title="The account could not be read" tone="warning">{read ? unreadText(read) : null}</StateNotice> : null}
      {policy?.reasons.length ? <div><h4 className="ui m-0 mb-1.5 text-sm font-medium">The owner still has to set</h4><ReasonList codes={policy.reasons} /></div>
        : account.unresolved.length ? <div><h4 className="ui m-0 mb-1.5 text-sm font-medium">The owner still has to set</h4><ReasonList codes={account.unresolved} /></div> : null}
      {risk?.candidates.length ? (
        <DataTable caption="Risk checks of the latest signals" ariaLabel={`Account risk ${account.account_id}`} className="mb-0">
          <thead><tr><th scope="col">Signal</th><th scope="col">Check</th><th scope="col">Why</th><th scope="col">Size</th></tr></thead>
          <tbody>
            {risk.candidates.map((item) => (
              <tr key={item.requested_target?.signal_id ?? item.assessment_hash ?? "none"}>
                <th scope="row">{targetText(item)}{item.requested_target ? <div className="text-xs font-normal text-fg-muted"><When value={item.requested_target.decided_at} /></div> : null}</th><td><State code={item.status} /></td>
                <td>{item.reasons.length ? <ReasonList codes={item.reasons} /> : <Missing>None</Missing>}</td><td>{sizingText(item)}{sizingReasons(item).length ? <ReasonList codes={sizingReasons(item)} /> : null}</td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      ) : risk ? <div><p className="ui m-0 text-fg-muted">No signal has been checked against this account.</p>{risk.reasons.length ? <div className="mt-1.5"><ReasonList codes={risk.reasons} /></div> : null}</div> : null}
      {summary ? (
        <div data-ledger={account.account_id}>
          <h4 className="ui m-0 mb-2 text-sm font-medium">Simulated orders</h4>
          <Facts items={[
            { label: "Orders", value: countWords(summary.decisions, { REJECTED: "refused" }) ?? "None" },
            { label: "Refused because", value: Object.keys(summary.rejections_by_reason).length ? <ReasonList codes={Object.keys(summary.rejections_by_reason)} /> : "None refused" },
            { label: "Open positions", value: summary.open_positions },
            ...Object.entries(summary.equity_by_scenario).map(([name, equity]) => ({ label: `Account value, ${codeWords(name).toLowerCase()} costs`, value: `${equity} ${account.base_currency}` })),
            ...(value?.ledger?.not_applicable_controls.length ? [{ label: "Limits the owner marked as not used", value: value.ledger.not_applicable_controls.map(codeWords).join(", ") }] : []),
          ]} />
        </div>
      ) : value?.reasons?.length ? <div><h4 className="ui m-0 mb-1.5 text-sm font-medium">Why there are no simulated orders</h4><ReasonList codes={value.reasons} /></div> : null}
    </article>
  );
}

export function PaperView({ overview, overviewUnavailable, capture, signals, signalsUnavailable, incubation, incubationUnavailable, accounts, accountsUnavailable, reads, symbol, selection }: {
  overview?: TerminalOverview; overviewUnavailable: string; capture: EvidenceResult<CaptureAvailability>;
  signals?: TerminalSignal[]; signalsUnavailable: string; incubation?: TerminalIncubation; incubationUnavailable: string;
  accounts?: TerminalAccount[]; accountsUnavailable: string; reads: EvidenceResult<PaperAccountLedger>[]; symbol?: TerminalSymbol; selection: CompareSelection;
}) {
  const unread = <Missing>Could not be read</Missing>;
  return (
    <>
      <section aria-label="Paper overview">
        <Facts items={[
          { label: "Latest signal", value: overview ? overview.latest_signal_at ? <When value={overview.latest_signal_at} /> : "None recorded" : unread },
          { label: "Paper trades", value: overview ? countWords(overview.incubation_fills) ?? "None recorded" : unread },
          { label: "Live price recording", value: <Link href="/evidence">{capture.state === "AVAILABLE" ? codeWords(capture.value.state) : "Could not be read"}</Link> },
          { label: "Accounts with complete rules", value: accounts ? `${accounts.filter((account) => account.policy_status === "ACTIVE").length} of ${accounts.length}` : unread },
        ]} />
        {overview ? null : <StateNotice title="The paper summary could not be read" tone="warning" className="mt-3">{overviewUnavailable}</StateNotice>}
      </section>

      <RecordSection level={2} title="Signals" description="What the watched candidates would do now. A signal is followed on paper at the next price, and never becomes an order.">
        {symbol || signals?.length ? <MarketFilter symbol={symbol} view="paper" /> : null}
        {!signals ? <StateNotice title="The signals could not be read" tone="warning">{signalsUnavailable}</StateNotice>
          : signals.length ? <SignalTable signals={signals} selection={selection} />
            : <StateNotice title={symbol ? `No signal for ${symbol}` : "No signal yet"}>Signals start once the test on unseen data has run and the owner has chosen which candidates to watch.</StateNotice>}
      </RecordSection>

      <RecordSection level={2} title="Paper test" description={<>Every candidate trades the same size, so results can be compared. <Term id="paper-trading">Paper trading</Term> uses no real money.</>}>
        {!incubation ? <StateNotice title="The paper test could not be read" tone="warning">{incubationUnavailable}</StateNotice>
          : incubation.state === "AVAILABLE" && incubation.report.candidates.length ? <IncubationTable report={incubation.report} selection={selection} />
            : <StateNotice title="No paper trade yet">Only candidates that passed the test on unseen data are followed here.</StateNotice>}
        {incubation ? <p className="ui m-0 mt-2 text-xs text-fg-muted">{[incubation.report.sizing, incubation.report.cost_mode].map((code) => <span key={code} title={code}>{reasonText(code)} </span>)}<span title={incubation.report.funding}>{incubation.report.funding === "NOT_MODELLED" ? "Funding payments are not included." : `Funding: ${codeWords(incubation.report.funding).toLowerCase()}.`}</span></p> : null}
      </RecordSection>

      <RecordSection level={2} title="Paper accounts" description="An account needs every rule set by the owner before a size is calculated. Nothing is filled in for you.">
        {!accounts ? <StateNotice title="The accounts could not be read" tone="warning">{accountsUnavailable}</StateNotice>
          : accounts.length ? <div className="divide-y divide-line-subtle rounded-md border border-line-subtle">{accounts.map((account, index) => <AccountRecord key={account.account_id} account={account} read={reads[index]} />)}</div>
            : <StateNotice title="No paper account yet">The owner registers one and sets its risk limits. Until then no size and no account value can be shown.</StateNotice>}
      </RecordSection>
    </>
  );
}
