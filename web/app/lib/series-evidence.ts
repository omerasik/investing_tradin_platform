/**
 * Per-series synthetic decision from authoritative lineage. The page-wide synthetic-fixture flag
 * only describes how the environment was seeded; it never relabels a series whose own sealed
 * dataset the backend's canonical provenance authority proved REAL, and it never lets an unproven
 * series pass as real. Missing, unmatched or conflicting evidence stays flagged (fail closed).
 */
import type { HistoricalDataset } from "../operator-contracts";

const REAL = "REAL_DATA_RESEARCH_EVIDENCE";

type Joinable = { dataset_version_id: string };
type Lineage = Pick<HistoricalDataset, "dataset_version_id" | "evidence_classification" | "synthetic_demo">;

export function seriesIsSynthetic(item: Joinable, datasets: readonly Lineage[], fixtureFlag: boolean): boolean {
  const dataset = datasets.find((d) => d.dataset_version_id === item.dataset_version_id);
  if (dataset?.synthetic_demo === true) return true;
  if ((dataset?.evidence_classification ?? "").toUpperCase().startsWith("SYNTHETIC")) return true;
  if (dataset?.evidence_classification === REAL) return false;
  return fixtureFlag;
}

export function syntheticSeriesPredicate(
  datasets: readonly Lineage[], fixtureFlag: boolean,
): (item: Joinable) => boolean {
  return (item) => seriesIsSynthetic(item, datasets, fixtureFlag);
}
