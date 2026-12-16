/**
 * UX-1: which catalogued series the chart opens with when the URL names none.
 *
 *  1. Exactly one series whose own sealed dataset is proven REAL (and not flagged synthetic):
 *     that series. Real market history comes before generated fixtures.
 *  2. More than one proven-real series: no default. Choosing between real datasets is the
 *     reader's decision, so the page asks instead of guessing (``AMBIGUOUS_REAL``).
 *  3. No proven-real series: the first non-synthetic series (catalogued research windows first),
 *     then, only when the catalogue holds nothing else, the first synthetic fixture -- which the
 *     page labels as synthetic everywhere it is shown.
 *
 * Only the default changes. An explicitly requested series or symbol is never replaced by this
 * (the chart page resolves explicit requests before it ever asks for a default).
 */
import { evidenceClass } from "./evidence-class";

type Series = { dataset_version_id: string; window: unknown | null };
type Lineage = { dataset_version_id: string; evidence_classification?: string | null; synthetic_demo?: boolean | null };

export type DefaultSelection<T> =
  | { kind: "REAL"; series: T }
  | { kind: "AMBIGUOUS_REAL"; candidates: T[] }
  | { kind: "NON_SYNTHETIC"; series: T }
  | { kind: "SYNTHETIC_ONLY"; series: T }
  | { kind: "EMPTY" };

export function defaultChartSeries<T extends Series>(
  catalog: readonly T[],
  datasets: readonly Lineage[],
  isSynthetic: (item: T) => boolean,
): DefaultSelection<T> {
  if (catalog.length === 0) return { kind: "EMPTY" };
  const lineage = (item: T) => datasets.find((dataset) => dataset.dataset_version_id === item.dataset_version_id);
  const real = catalog.filter((item) => {
    const dataset = lineage(item);
    return evidenceClass(dataset?.evidence_classification, isSynthetic(item) || dataset?.synthetic_demo === true) === "REAL";
  });
  if (real.length === 1) return { kind: "REAL", series: real[0] };
  if (real.length > 1) return { kind: "AMBIGUOUS_REAL", candidates: real };
  const ordered = [...catalog.filter((item) => item.window), ...catalog.filter((item) => !item.window)];
  const nonSynthetic = ordered.find((item) => !isSynthetic(item));
  if (nonSynthetic) return { kind: "NON_SYNTHETIC", series: nonSynthetic };
  return { kind: "SYNTHETIC_ONLY", series: ordered[0] };
}
