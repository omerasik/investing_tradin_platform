/**
 * Recorded reason codes of the research pages in plain sentences. Presentation only: the exact code
 * stays in the tooltip, and a code that is not listed is written as words, never given a new meaning.
 */
const REASONS: Record<string, string> = {
  SEARCH_TIER_RESULTS_REQUIRE_A_DECIMAL_AUTHORITY_RERUN: "The results come from a fast search. The chosen variants still need an exact recalculation.",
  COST_POLICY_GROSS_NON_PROMOTABLE_NO_VERIFIED_FEE_SCHEDULE: "Trading costs are left out, because no verified fee schedule exists.",
  BOUND_DATASET_TIER_NOT_PROFESSIONAL: "The prices are public archive data, not a professional data source.",
  NO_VERIFIED_FEE_SCHEDULE_OR_6: "No verified fee schedule is recorded.",
  COST_POLICY_UNSET_OR_6: "No cost rules are recorded for this study.",
  VENUE_FEES_NOT_VERIFIED_BY_THIS_VIEW: "Fees are recorded, but not verified here.",
  COST_MODE_GROSS_NON_PROMOTABLE: "The study was run without costs.",
  NO_APPROVED_SLIPPAGE_SCENARIO_OR_6: "No slippage assumption is approved.",
  FUNDING_NOT_MODELLED: "Funding payments are not calculated.",
  FEWER_THAN_TWO_RECORDED_PARAMETERS: "The study has fewer than two settings.",
  X_PARAMETER_REQUIRED: "Choose the setting for the columns.",
  Y_PARAMETER_REQUIRED: "Choose the setting for the rows.",
  X_AND_Y_MUST_DIFFER: "Choose two different settings.",
  METRIC_REQUIRED: "Choose a result to show.",
  NO_RECORDED_METRIC: "No variant has this result recorded.",
  NO_EVALUATED_TRIAL: "No variant has a result yet.",
  STUDY_COST_POLICY_DOES_NOT_REPORT_BREAK_EVEN: "This study does not record a cost limit.",

  // What each step towards the paper test waits on.
  NO_STUDY_REGISTERED: "No study is recorded.",
  NO_RESEARCH_WINDOW_CATALOGUED: "No price history for research is in the catalogue.",
  NO_RESEARCH_WINDOW_KNOWN_TO_THIS_PROCESS: "This server knows of no price history for research.",
  CANDIDATES_NOT_FROZEN: "No candidates are chosen for this study yet.",
  NOTHING_PENDING_EVERY_FINISHED_STUDY_IS_FROZEN: "Every finished study already has its candidates.",
  NOTHING_PENDING_EVERY_FROZEN_SET_IS_ESTABLISHED: "Every chosen set is already recalculated.",
  NO_PREREGISTRATION_RECORDED_FOR_THIS_CYCLE: "No test plan is written down for this round.",
  MISSING_OWNER_HOLDOUT_END_ACCEPTANCE_CRITERIA_MINIMUM_TRADES_INCUBATION_LENGTH:
    "The owner has not set the end date, pass rules, minimum number of trades and length of the paper test.",
  MISSING_VERIFIED_FEE_SCHEDULE_AND_STRESS_ENVELOPE_OR_6: "Verified fees and the slippage assumptions are missing.",
  NO_ESTABLISHED_DECIMAL_SELECTION_TO_PREREGISTER: "No candidate is recalculated exactly yet, so there is nothing to plan a test for.",
  NO_ACTIVE_WATCH_LIST: "No watch list is chosen.",
  FORWARD_BARS_OF_THIS_CYCLE_ARE_NOT_EVALUATED_UNTIL_ITS_HOLDOUT_IS_OPENED: "New prices are not used until the test on unseen data has run.",
  NO_INCUBATING_CANDIDATE_HOLDOUT_NOT_OPENED: "No candidate has passed the test on unseen data, because it has not run.",
  NO_PAPER_ACCOUNT_REGISTERED: "No paper account exists.",
  HOLDOUT_ALREADY_OPENED_FOR_THIS_CYCLE: "The unseen data of this round has already been used. It can be used once.",

  // Trades and equity of one backtest.
  NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT: "This backtest was run without saving its trades. Nothing is rebuilt or estimated afterwards.",
  EVERY_CONSECUTIVE_BAR_PAIR_IS_EXACTLY_24_HOURS_APART: "Every bar is exactly one day after the one before it.",
  RESEARCH_REPLAY_OF_CLOSE_TO_CLOSE_EXPOSURE_NOT_EXECUTABLE_RETURNS: "Simulated from closing prices. Nobody could have traded exactly these returns.",
  ENGINEERING_ONLY_SYNTHETIC_FIXTURE_NOT_MARKET_DATA: "The prices are made up to test the software. They are not market data.",
  DESCRIPTIVE_ONLY_RETROSPECTIVE_NO_PERFORMANCE_OR_EXECUTABLE_RETURN_CLAIM: "It describes the past only. It makes no claim about performance.",

  // What one candidate still lacks.
  DECIMAL_SELECTION_NOT_ESTABLISHED: "The exact recalculation did not confirm the selection.",
  ESTABLISHED_DECIMAL_SELECTION_OF_THIS_CANDIDATE_NOT_RECORDED: "No exact recalculation confirms this candidate.",
  PREREGISTRATION_NOT_AUTHORIZED: "The test plan is not authorized.",
  HOLDOUT_NOT_OPENED_FOR_THIS_PREREGISTRATION: "The unseen data has not been opened for this test plan.",
  HOLDOUT_VALIDATION_NOT_RECORDED: "No result on unseen data is recorded.",
  HOLDOUT_FAILED_REJECTED_TERMINAL: "The candidate failed on unseen data. This is final.",
  MISSING_OWNER_AUTHORIZATION: "The owner's authorization is missing.",
  MISSING_OWNER_HOLDOUT_END_OR_7: "The owner has not set the end date of the unseen data.",
  MISSING_OWNER_ACCEPTANCE_CRITERIA_OR_7: "The owner has not set the pass rules.",
  MISSING_OWNER_MINIMUM_TRADES_OR_7: "The owner has not set the minimum number of trades.",
  MISSING_OWNER_INCUBATION_LENGTH_OR_7: "The owner has not set how long the paper test runs.",
  NO_FORWARD_PAPER_FILL_EVIDENCE: "No paper trade is recorded.",
  MISSING_LIVE_REPLAY_FILL_PARITY_EVIDENCE: "No check compares the paper trades with a replay.",
  MISSING_PERSISTED_RUNNER_LIVENESS_EVIDENCE: "There is no record that the runner stayed on.",
  FORWARD_FUNDING_NOT_MODELLED_IN_PAPER_INCUBATION: "Funding payments are not part of the paper test.",
  FORWARD_EVIDENCE_NOT_COST_COMPLETE: "The paper results do not include every cost.",

  // Paper results and paper risk.
  UNIT_EXPOSURE_PENDING_OR_11: "Every trade has a size of one until the owner sets the risk limits.",
  GROSS_NON_PROMOTABLE: "Results are before costs.",
  ACTIVATION_READINESS_UNAVAILABLE: "The state of the steps could not be read.",
  CANDIDATE_HAS_NO_PAPER_FILL_IN_THE_CURRENT_CYCLE: "This candidate has no paper trade in this round.",
  NO_STORED_PARITY_ASSESSMENT_FOR_CANDIDATE_IN_CYCLE: "No comparison with a replay is stored for this candidate.",
  NO_STORED_FUNDING_EVIDENCE_FOR_CANDIDATE_IN_CYCLE: "No funding record is stored for this candidate.",
  NO_STORED_INCUBATING_SIGNAL_TARGET_FOR_CANDIDATE_IN_CYCLE: "No signal from the paper test is stored for this candidate.",
  NO_ACCOUNT_BOUND_BY_AUTHORIZED_EXIT_CRITERIA: "No account is linked to this candidate by authorized rules.",
  NO_ACCOUNT_RESOLVED_FOR_THIS_VIEW: "No account is linked to this candidate.",
  ACCOUNT_POLICY_UNCONFIGURED: "The account's rules are not complete.",
  ACCOUNT_POLICY_NOT_RESOLVED: "The account's rules could not be confirmed.",
  NO_ACCOUNT_POLICY_RECORDED: "The account has no rules recorded.",
  ACCOUNT_NOT_REGISTERED: "The account is not registered.",
  KILL_SWITCH_ACTIVE: "The stop switch is on.",
  KILL_SWITCH_STATE_UNREADABLE: "The state of the stop switch could not be read.",
  DAILY_LOSS_LIMIT_REACHED: "The daily loss limit is reached.",
  DRAWDOWN_LIMIT_REACHED: "The limit for the largest fall is reached.",
  POSITION_NOTIONAL_LIMIT: "The position would be larger than the limit.",
  ORDER_NOTIONAL_LIMIT: "The order would be larger than the limit.",
  REFERENCE_PRICE_MISSING: "No reference price is recorded.",
  REFERENCE_PRICE_STALE: "The reference price is too old.",
  NO_ORDER_ALREADY_AT_TARGET: "The position already matches the signal.",
  NO_PROVEN_MARK_SUPPLIED: "No proven price is stored to value the open position.",
  MISSING_VERIFIED_FEE_SCHEDULE_OR_6: "Verified fees are missing.",
  SLIPPAGE_ENVELOPE_NOT_OWNER_APPROVED_OR_6: "The owner has not approved the slippage assumptions.",
  FUNDING_EVIDENCE_IS_NEVER_A_CHARGE_IN_V1: "Funding is recorded but never charged here.",
  POSITION_CHAIN_BROKEN: "The recorded positions have a gap.",

  // How much cost a candidate could bear.
  MISSING_VERIFIED_ACCOUNT_FEES: "The account's fees are not verified.",
  NO_AUTHORITATIVE_DECIMAL_BASELINE: "There is no exact recalculation to start from.",
  DEVELOPMENT_BOUNDARY_NOT_ESTABLISHED: "It is not confirmed that the test ended before the unseen data.",
  BASELINE_NOT_UNFUNDED_GROSS: "The starting result is not a plain result before costs.",
  SPREAD_IS_DIAGNOSTIC_NEVER_A_SLIPPAGE_MODEL: "The recorded spread is shown for information and never used as slippage.",
  SCENARIO_REMAINDER_EXCLUDES_FEES_SPREAD_AND_FUNDING: "What is left after slippage still leaves out fees, spread and funding.",
};

const DETAILED: [RegExp, (value: string) => string][] = [
  [/^BLOCKED_OWNER_DECISION_OR_\d+:(.+)$/, reasonText],
  [/^BLOCKED_OWNER_DECISION_(OR_\d+)$/, (gate) => `The owner's decision ${gate.replace("_", "-")} is open.`],
  [/^STORED_EVIDENCE_REFUSED:(.+)$/, () => "The stored record failed its check, so it is not shown."],
  [/^COMPONENT_NOT_VERIFIED:([a-z]+)/, (part) => `The ${part} part is not verified.`],
  [/^MISSING_OWNER_APPROVAL(_OR_\d+)?$/, () => "The owner's approval is missing."],
  [/^MISSING_OWNER_([A-Z_]+?)(?:_OR_\d+)?$/, (name) => `The owner has not set the ${name.toLowerCase().replaceAll("_", " ")}.`],
  [/^FIXED_VALUE_REQUIRED:(.+)$/, (name) => `Choose one value for ${name}.`],
  [/^FIXED_VALUE_NOT_RECORDED:(.+)$/, (name) => `The value chosen for ${name} was not tested.`],
  [/^FIXED_PARAMETER_NOT_RECORDED:(.+)$/, (name) => `The study has no setting called ${name}.`],
];

export function reasonText(code: string): string {
  const known = REASONS[code];
  if (known) return known;
  for (const [pattern, text] of DETAILED) {
    const match = pattern.exec(code);
    if (match) return text(match[1]);
  }
  if (!/^[A-Z][A-Z0-9]*(_[A-Z0-9]+)+$/.test(code)) return code;
  const words = code.toLowerCase().replaceAll("_", " ");
  return `${words.charAt(0).toUpperCase()}${words.slice(1)}.`;
}
