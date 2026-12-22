/**
 * Where one recorded report stands against its corrections. A report is judged by what was recorded
 * about it, not only by its own kind: a first report that was later retracted is withdrawn, although
 * its own revision kind still reads INITIAL.
 */
export type NewsStanding = "CURRENT" | "CORRECTS" | "CORRECTED" | "RETRACTS" | "RETRACTED";

export type NewsRevision = {
  document_revision_id: string;
  revision_kind: string;
  correction_chain: readonly { predecessor_id: string; successor_id: string; relation: string }[];
};

export function newsStanding(item: NewsRevision): NewsStanding {
  const later = item.correction_chain.filter((link) => link.predecessor_id === item.document_revision_id).map((link) => link.relation.toUpperCase());
  if (later.some((relation) => relation.startsWith("RETRACT"))) return "RETRACTED";
  if (item.revision_kind === "RETRACTION") return "RETRACTS";
  if (later.some((relation) => relation.startsWith("CORRECT"))) return "CORRECTED";
  if (item.revision_kind === "CORRECTION") return "CORRECTS";
  return "CURRENT";
}
