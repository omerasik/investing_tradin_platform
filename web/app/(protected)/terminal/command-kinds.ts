/**
 * The commands this page may queue and the values each one needs, mirroring the input models in
 * research_terminal_commands_v1. No value is ever preset: the operator gives each one and the server checks it.
 */
export type Field = {
  name: string; label: string; hint?: string;
  /** A whole number; the server's own bounds are shown and checked again there. */
  range?: [number, number];
  options?: [value: string, label: string][];
  /** Filled from a study the operator picks, or typed. */
  source?: "family" | "dataset" | "running";
};

const FAMILY: Field = { name: "family", label: "Strategy", hint: "For example breakout_channel", source: "family" };
const DATASET: Field = { name: "dataset_version_id", label: "Price data version", source: "dataset" };
const SELECTION: Field[] = [
  { name: "metric", label: "Result to rank by", hint: "For example total_return" },
  { name: "direction", label: "Better means", options: [["HIGHER_IS_BETTER", "Higher"], ["LOWER_IS_BETTER", "Lower"]] },
  { name: "top_k", label: "How many to choose", range: [1, 50] },
];
const WORKERS: Field = { name: "workers", label: "Parallel jobs", range: [1, 4] };
const SYMBOL: Field = { name: "symbol", label: "Instrument", hint: "For example BTCUSDT" };
const START: Field = { name: "start_command_id", label: "Command that started it", source: "running" };

export const COMMANDS: Record<string, { label: string; text: string; fields: Field[]; stops?: string }> = {
  STRATEGY_SEARCH: { label: "Test a strategy with many settings", text: "Runs every planned combination of settings on past prices.", fields: [FAMILY, DATASET, WORKERS] },
  CANDIDATE_FREEZE: { label: "Choose a study's candidates", text: "Fixes the best variants by your rule. The choice cannot be changed later.", fields: [FAMILY, DATASET, ...SELECTION] },
  DECIMAL_RERUN: { label: "Recalculate the candidates exactly", text: "Computes the chosen variants again in exact decimal arithmetic. Use the same rule as for the choice.", fields: [FAMILY, DATASET, ...SELECTION, WORKERS] },
  HOLDOUT_VALIDATE: { label: "Check candidates on opened unseen data", text: "Works only after the owner has opened the unseen data.", fields: [{ name: "preregistration_hash", label: "Test plan", hint: "64 characters" }] },
  RESEARCH_WATCH_START: { label: "Start watching signals", text: "Follows new prices and records signals.", fields: [FAMILY, DATASET, SYMBOL, { name: "watchlist_id", label: "The owner's watch list" }] },
  RESEARCH_WATCH_STOP: { label: "Stop watching signals", text: "Stops a runner started from here.", fields: [START], stops: "RESEARCH_WATCH_START" },
  PAPER_INCUBATION_START: { label: "Start the paper test", text: "Follows candidates that passed on unseen data with simulated trades.", fields: [FAMILY, DATASET, SYMBOL] },
  PAPER_INCUBATION_STOP: { label: "Stop the paper test", text: "Stops a runner started from here.", fields: [START], stops: "PAPER_INCUBATION_START" },
};

export function commandLabel(kind: string): string | undefined {
  return COMMANDS[kind]?.label;
}

/** The typed inputs of one command. An empty number is null, so the server refuses it instead of reading zero. */
export function commandInputs(kind: string, values: Record<string, string>): Record<string, string | number | null> {
  return Object.fromEntries(COMMANDS[kind].fields.map((field) => {
    const text = (values[field.name] ?? "").trim();
    return [field.name, field.range ? (/^\d+$/.test(text) ? Number(text) : null) : text];
  }));
}
