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
};

const DETAILED: [RegExp, (value: string) => string][] = [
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
