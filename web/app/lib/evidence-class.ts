/**
 * Fail-closed evidence-class presentation. The backend's `evidence_classification` is the single
 * source of truth; this only maps it to a label/tone. Anything not positively recognised is
 * UNVERIFIED, never "real". A synthetic flag always wins over a "real" classification and a
 * disagreement is surfaced as a CONFLICT instead of being resolved silently.
 */
export type EvidenceClass = "SYNTHETIC" | "REAL" | "RECOVERED" | "CONFLICT" | "UNVERIFIED";

export function evidenceClass(classification: string | null | undefined, syntheticFlag?: boolean): EvidenceClass {
  const upper = (classification ?? "").trim().toUpperCase();
  const synthetic = upper.startsWith("SYNTHETIC");
  const real = upper === "REAL_DATA_RESEARCH_EVIDENCE";
  if (syntheticFlag === true && real) return "CONFLICT";
  if (synthetic || syntheticFlag === true) return "SYNTHETIC";
  if (/^(RECOVERED|RECONSTRUCTED)/.test(upper)) return "RECOVERED";
  if (real) return "REAL";
  return "UNVERIFIED";
}

export const EVIDENCE_CLASS_LABEL: Record<EvidenceClass, string> = {
  SYNTHETIC: "SYNTHETIC - NOT MARKET DATA",
  REAL: "REAL DATA (VERIFIED PROVENANCE)",
  RECOVERED: "RECOVERED / RECONSTRUCTED - NOT ORIGINAL FEED",
  CONFLICT: "CONFLICT - TREAT AS UNVERIFIED",
  UNVERIFIED: "PROVENANCE UNVERIFIED",
};

/** The same classes in one word, for dense rows; the full label belongs in the tooltip. */
export const EVIDENCE_CLASS_SHORT: Record<EvidenceClass, string> = {
  SYNTHETIC: "Synthetic",
  REAL: "Verified",
  RECOVERED: "Reconstructed",
  CONFLICT: "Conflicting",
  UNVERIFIED: "Unverified",
};

export const EVIDENCE_CLASS_BADGE: Record<EvidenceClass, string> = {
  SYNTHETIC: "badge badge-warning",
  REAL: "badge badge-available",
  RECOVERED: "badge badge-blocked",
  CONFLICT: "badge badge-danger",
  UNVERIFIED: "badge badge-unavailable",
};

/** One class for a set of records: a synthetic one always wins; a mixed or empty set is never "real". */
export function combinedEvidenceClass(classifications: readonly string[]): EvidenceClass | null {
  if (classifications.length === 0) return null;
  const kinds = classifications.map((value) => evidenceClass(value));
  if (kinds.includes("SYNTHETIC")) return "SYNTHETIC";
  return kinds.every((kind) => kind === kinds[0]) ? kinds[0] : "UNVERIFIED";
}
