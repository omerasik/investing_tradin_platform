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

/** Related evidence-review screens as one compact row of links. */
export function EvidenceReviewLinks({ current }: { current: EvidenceReviewPage }) {
  return (
    <nav aria-label="Evidence review" className="research-workflow mb-4" data-evidence-review-nav>
      <ol className="m-0 flex list-none flex-wrap items-center gap-1.5 p-0">
        <li className="mr-1 text-2xs font-semibold uppercase tracking-wider text-fg-subtle" aria-hidden="true">Related</li>
        {EVIDENCE_REVIEW_LINKS.map((link) => {
          const active = link.id === current;
          const className = "inline-flex h-7 items-center rounded-md border px-2.5 text-xs no-underline transition-colors";
          return (
            <li key={link.id} className={active ? "active" : undefined}>
              {active ? (
                <span aria-current="page" title={link.kind} className={`${className} border-accent/40 bg-accent-soft font-semibold text-fg`}>
                  <span className="research-workflow-label">{link.label}</span>
                </span>
              ) : (
                <Link href={link.href} title={link.kind} className={`${className} border-line text-fg-muted hover:border-line-strong hover:text-fg`}>
                  <span className="research-workflow-label">{link.label}</span>
                  <span className="sr-only">: {link.kind}</span>
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
