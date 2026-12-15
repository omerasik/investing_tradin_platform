/**
 * UX-1 command palette: the catalogued market series with their evidence class, read through
 * the same GET-only authority proxy the pages use. Pure so it can be tested without a browser.
 *
 * The sealed-dataset list is paged exactly like the server-side ``getAllHistoricalDatasets``
 * (100 per page, at most 1000). When that list cannot be read in full -- a page fails or the
 * bound is reached with more remaining -- the result says so (``lineageComplete: false``) and
 * any series whose dataset was not read stays "provenance unverified": incompleteness is never
 * turned into a stronger claim.
 */
import { evidenceClass, type EvidenceClass } from "./evidence-class";
import { seriesIsSynthetic } from "./series-evidence";

export type PaletteCatalogItem = {
  manifest_hash: string; label: string; dataset_version_id: string; instrument: string | null;
  tier_ceiling: string; frame_kind: string;
};
export type PaletteDataset = { dataset_version_id: string; evidence_classification?: string | null; synthetic_demo?: boolean | null };
type DatasetPage = { items?: PaletteDataset[]; page?: { has_more?: boolean } };

export type SeriesEntry = { href: string; title: string; detail: string; evidence: EvidenceClass };
export type PaletteSeries = { entries: SeriesEntry[]; lineageComplete: boolean };

export const DATASET_PAGE_LIMIT = 100;
export const DATASET_MAX_ROWS = 1000;

/** Reads every dataset page up to the bound. ``fetchPage`` returns null when a page cannot be read. */
export async function readAllDatasets(fetchPage: (offset: number) => Promise<DatasetPage | null>):
  Promise<{ datasets: PaletteDataset[]; complete: boolean }> {
  const datasets: PaletteDataset[] = [];
  for (let offset = 0; offset < DATASET_MAX_ROWS; offset += DATASET_PAGE_LIMIT) {
    const page = await fetchPage(offset);
    if (!page) return { datasets, complete: false };
    datasets.push(...(page.items ?? []));
    if (page.page?.has_more !== true) return { datasets, complete: true };
  }
  return { datasets, complete: false };
}

export function paletteEntries(catalog: readonly PaletteCatalogItem[], datasets: readonly PaletteDataset[], fixtureFlag: boolean): SeriesEntry[] {
  return catalog.map((item) => {
    const dataset = datasets.find((entry) => entry.dataset_version_id === item.dataset_version_id);
    const synthetic = seriesIsSynthetic(item, datasets as Parameters<typeof seriesIsSynthetic>[1], fixtureFlag);
    return {
      href: `/chart?series=${encodeURIComponent(item.manifest_hash)}`,
      title: item.instrument ? `${item.instrument} · ${item.label}` : item.label,
      detail: `${item.frame_kind} · ceiling ${item.tier_ceiling}`,
      evidence: evidenceClass(dataset?.evidence_classification, synthetic || dataset?.synthetic_demo === true),
    };
  });
}

const target = (path: string) => "/api/authorities?target=" + encodeURIComponent("/operator-dashboard" + path);

/** One read of the series catalogue and its dataset lineage; called each time the palette opens. */
export async function loadPaletteSeries(fixtureFlag: boolean, fetcher: typeof fetch = fetch): Promise<PaletteSeries | "UNAVAILABLE"> {
  try {
    const [catalogResponse, lineage] = await Promise.all([
      fetcher(target("/chart-series"), { cache: "no-store" }),
      readAllDatasets(async (offset) => {
        const response = await fetcher(target(`/historical-datasets?limit=${DATASET_PAGE_LIMIT}&offset=${offset}`), { cache: "no-store" });
        return response.ok ? ((await response.json()) as DatasetPage) : null;
      }).catch(() => ({ datasets: [], complete: false })),
    ]);
    if (!catalogResponse.ok) return "UNAVAILABLE";
    const catalog = (await catalogResponse.json()) as { items?: PaletteCatalogItem[] };
    return { entries: paletteEntries(catalog.items ?? [], lineage.datasets, fixtureFlag), lineageComplete: lineage.complete };
  } catch {
    return "UNAVAILABLE";
  }
}
