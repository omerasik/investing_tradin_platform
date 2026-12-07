import { EVIDENCE_CLASS_BADGE, EVIDENCE_CLASS_LABEL, evidenceClass } from "../lib/evidence-class";

/** Plain-text class plus colour, so evidence class never depends on colour alone; the raw backend value stays visible. */
export function ResearchStatusBadge({ classification, syntheticFlag }: { classification: string; syntheticFlag?: boolean }) {
  const kind = evidenceClass(classification, syntheticFlag);
  return (
    <span className={EVIDENCE_CLASS_BADGE[kind]} data-evidence-class={kind}>
      <strong>{EVIDENCE_CLASS_LABEL[kind]}</strong>
      <small>{classification}</small>
    </span>
  );
}
