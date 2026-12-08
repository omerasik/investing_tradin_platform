import Link from "next/link";

export type EvidenceReviewPage = "markets" | "chart" | "results" | "pit-coverage" | "campaign" | "review-queue" | "watchlist";

/** Fixed, read-only hops between the evidence-review screens. Links only; nothing here acts. */
export const EVIDENCE_REVIEW_LINKS: ReadonlyArray<{ id: EvidenceReviewPage; href: string; label: string; kind: string }> = [
  { id: "markets", href: "/markets", label: "Market data", kind: "Sources & sealed datasets" },
  { id: "chart", href: "/chart", label: "Charts", kind: "Historical bars · not live prices" },
  { id: "results", href: "/strategy-lab", label: "Research results", kind: "Studies · search-tier, gross" },
  { id: "pit-coverage", href: "/pit-coverage", label: "PIT coverage", kind: "What evidence exists" },
  { id: "campaign", href: "/campaign-summary", label: "Campaign summary", kind: "GROSS_NON_PROMOTABLE counts" },
  { id: "review-queue", href: "/opportunities", label: "Opportunity Review", kind: "Missing evidence queue" },
  { id: "watchlist", href: "/watchlist", label: "Watch list (OR-9)", kind: "Gate status · preparation only" },
];

export function EvidenceReviewLinks({ current }: { current: EvidenceReviewPage }) {
  return (
    <nav aria-label="Evidence review" className="research-workflow margin-bottom-24" data-evidence-review-nav>
      <ol className="research-workflow-steps">
        {EVIDENCE_REVIEW_LINKS.map((link) => {
          const active = link.id === current;
          const label = <><span className="research-workflow-label">{link.label}</span><span className="research-workflow-kind">{link.kind}</span></>;
          return (
            <li key={link.id} className={active ? "active" : undefined}>
              {active ? <span aria-current="page">{label}</span> : <Link href={link.href}>{label}</Link>}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
