import type { StrategyLabTrialQuery } from "../../lib/data-access";

/** The strategy lab's address: which study, which part of it and which filters. Malformed values are dropped, never echoed. */
export type Params = {
  terminal_context?: string;
  study?: string; view?: string; family?: string; instrument?: string; study_offset?: string;
  sort?: string; dir?: string; outcome?: string; frozen?: string; offset?: string; limit?: string; trial?: string;
  /** Settings map: column and row setting, the result shown, and fixed values as comma-joined ``name:value`` pairs. */
  hx?: string; hy?: string; hm?: string; hf?: string;
};
export type RawParams = Omit<Params, "hf"> & { hf?: string | string[] };

export const VIEWS = ["overview", "variants", "settings", "costs"] as const;
export type View = typeof VIEWS[number];

const FIXED_PAIR = /^([a-z][a-z0-9_]{0,63}):([A-Za-z0-9_.-]{1,64})$/;

export function pick(value: string | undefined, pattern: RegExp): string | undefined {
  return value && pattern.test(value) ? value : undefined;
}

/** An address that names a variant or a map selection opens the part that shows it. */
export function viewOf(raw: RawParams): View {
  const asked = VIEWS.find((view) => view === raw.view);
  return asked ?? (raw.trial ? "variants" : raw.hx || raw.hy || raw.hm ? "settings" : "overview");
}

/**
 * Fixed map values from the address, exactly as given. Malformed pairs and pairs naming a current
 * axis are dropped (an axis cannot also be fixed); nothing is defaulted, and a repeated name is
 * passed on so the server refuses it rather than this page choosing one.
 */
export function fixedPairs(raw: string | string[] | undefined, axes: (string | undefined)[]): [string, string][] {
  const items = (Array.isArray(raw) ? raw : raw ? [raw] : []).flatMap((value) => value.split(","));
  const pairs: [string, string][] = [];
  for (const item of items) {
    const match = FIXED_PAIR.exec(item);
    if (match && !axes.includes(match[1])) pairs.push([match[1], match[2]]);
  }
  return pairs;
}

export function boundedInt(value: string | undefined, max: number): number {
  const parsed = value && /^\d{1,6}$/.test(value) ? Number(value) : 0;
  return Math.min(parsed, max);
}

export function labHref(params: Params, overrides: Partial<Params> = {}): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries({ ...params, ...overrides })) if (value) query.set(key, value);
  const text = query.toString();
  return text ? `/strategy-lab?${text}` : "/strategy-lab";
}

export type TrialQuery = StrategyLabTrialQuery;
