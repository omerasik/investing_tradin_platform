import { readFileSync } from "node:fs";
import { join } from "node:path";

/** The indicator fixture's own frame: synthetic bars with a declared interval (see generate_chart_indicator_fixtures.py). */
export const INDICATOR_CHART_HASH = "e".repeat(64);
const DATASET = "e0e0e0e0-e0e0-4e0e-8e0e-e0e0e0e0e0e0";

type Json = Record<string, unknown>;
type Page = { candles: Json; indicators: Json & { indicators: Json[] } };
/** ``tampered``: a well-formed answer calculated for other candles. ``down``: HTTP 503. */
export type IndicatorStubMode = "ok" | "tampered" | "down";
let mode: IndicatorStubMode = "ok";
export const setIndicatorStubMode = (next: IndicatorStubMode) => { mode = next; };

const pages = () => JSON.parse(readFileSync(join(__dirname, "fixtures", "chart-indicators.json"), "utf8")) as Record<string, Page>;
export const indicatorChartSeries = () => pages()["1h"].candles.series as Json;

/** Never computes: it selects the requested indicators from the fixture and refuses anything else. */
export function chartIndicatorsResponse(url: URL): { status: number; body: unknown } | undefined {
  if (url.pathname === "/operator-dashboard/historical-datasets") {
    return { status: 200, body: { state: "AVAILABLE", page: { limit: 100, offset: 0, returned: 1, has_more: false }, items: [{
      dataset_version_id: DATASET, version: "fictional-bars-1", evidence_classification: "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY", synthetic_demo: true,
      provenance_reasons: [], observation_count: 1, status: "SEALED", provider: "fixture", dataset_name: "Fictional bars", valid_from: "2026-05-01T00:00:00Z",
    }] } };
  }
  const match = new RegExp(`^/operator-dashboard/chart-series/${INDICATOR_CHART_HASH}/(candles|indicators)$`).exec(url.pathname);
  if (!match) return undefined;
  const page = pages()[url.searchParams.get("timeframe") ?? ""];
  if (!page) return { status: 422, body: { detail: "Unsupported chart timeframe." } };
  if (match[1] === "candles") return { status: 200, body: page.candles };
  if (mode === "down") return { status: 503, body: { detail: "Chart indicators unavailable." } };
  const wanted = url.searchParams.getAll("indicator");
  const indicators = wanted.map((key) => page.indicators.indicators.find((item) => item.key === key));
  if (wanted.length === 0 || indicators.includes(undefined)) return { status: 422, body: { detail: "indicator_not_in_fixture" } };
  const openAt = page.indicators.open_at as string[];
  return { status: 200, body: { ...page.indicators, indicators, ...(mode === "tampered" ? { open_at: [...openAt.slice(1), openAt[0]] } : {}) } };
}
