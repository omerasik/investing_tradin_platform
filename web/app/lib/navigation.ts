/**
 * UX-1: the product's information architecture. Eight workspaces, each owning its pages; every
 * protected route appears exactly once (scripts/test-navigation.mjs checks this against the
 * route folders, so a new page cannot be orphaned and no destination is listed twice).
 *
 * Pure data and helpers (no React), so the sidebar, the workspace tabs, the breadcrumb and the
 * command palette all read one source. Icons are mapped by workspace id in the client shell.
 * Navigation grants nothing: every page keeps its own server-side authority reads.
 */
export type WorkspaceId =
  | "overview"
  | "markets"
  | "research"
  | "opportunities"
  | "investing"
  | "portfolio-risk"
  | "paper"
  | "data-system";

export type NavPage = {
  href: string;
  /** Short tab / palette label. */
  label: string;
  /** One line on what the page holds, shown in the command palette. */
  description: string;
  /** Extra palette search terms (old names, synonyms). */
  keywords?: string[];
};

export type Workspace = {
  id: WorkspaceId;
  label: string;
  /** What the workspace is for, in the reader's language. */
  summary: string;
  pages: NavPage[];
};

export const WORKSPACES: readonly Workspace[] = [
  {
    id: "overview",
    label: "Overview",
    summary: "Daily starting point: markets, research status and what needs attention",
    pages: [
      { href: "/dashboard", label: "Command Center", description: "Markets, capabilities and required actions", keywords: ["home", "dashboard"] },
    ],
  },
  {
    id: "markets",
    label: "Markets",
    summary: "Historical market data, charts and instruments",
    pages: [
      { href: "/chart", label: "Chart", description: "Candlestick chart of one catalogued historical series", keywords: ["market chart", "candles", "ohlc", "price"] },
      { href: "/markets", label: "Market data", description: "Data sources, admission and sealed datasets", keywords: ["market sources", "datasets", "providers"] },
      { href: "/instruments", label: "Instruments", description: "Canonical instrument identities and mappings", keywords: ["symbols", "instrument workstation"] },
    ],
  },
  {
    id: "research",
    label: "Research",
    summary: "From evidence to studies, comparison and validation",
    pages: [
      { href: "/terminal", label: "Research Terminal", description: "Evidence, studies, validation and paper readiness on one page", keywords: ["terminal", "workflow"] },
      { href: "/strategy-lab", label: "Strategy Lab", description: "Studies, trials, heatmaps and robustness (search tier, gross)", keywords: ["explorer", "studies", "trials"] },
      { href: "/strategies", label: "Strategies", description: "Strategy definitions and versions", keywords: ["strategy laboratory"] },
      { href: "/backtests", label: "Backtests", description: "Recorded backtests and validation runs", keywords: ["validation", "experiments"] },
      { href: "/scorecards", label: "Scorecards", description: "Strategy scorecard metrics with evidence state", keywords: ["scorecard v2"] },
      { href: "/signals", label: "Signals", description: "Point-in-time signal lifecycle evidence", keywords: ["signal explorer"] },
      { href: "/regimes", label: "Regimes", description: "Regime model runs and uncertainty", keywords: ["regime engine"] },
      { href: "/campaign-summary", label: "Campaign summary", description: "Research campaign counts (gross, not promotable)", keywords: ["campaign"] },
    ],
  },
  {
    id: "opportunities",
    label: "Opportunities",
    summary: "Review candidates and the watch list; decision support, never orders",
    pages: [
      { href: "/opportunities", label: "Review queue", description: "Candidates with their missing evidence and owner gates", keywords: ["opportunity review"] },
      { href: "/watchlist", label: "Watch list", description: "Watch list gate status (owner decision OR-9)", keywords: ["or-9", "alerts"] },
    ],
  },
  {
    id: "investing",
    label: "Investing",
    summary: "Investment theses, fundamentals and news",
    pages: [
      { href: "/investments", label: "Investments", description: "Investment theses, reviews and portfolios", keywords: ["theses", "fundamentals"] },
      { href: "/portfolios", label: "My portfolios", description: "Personal holdings, transactions and P/L (user-entered, unverified)", keywords: ["holdings", "transactions", "my portfolio", "tracking"] },
      { href: "/news", label: "News & events", description: "Persisted news and event evidence", keywords: ["news", "events"] },
    ],
  },
  {
    id: "portfolio-risk",
    label: "Portfolio & Risk",
    summary: "Portfolio construction, exposure and risk decisions",
    pages: [
      { href: "/portfolio", label: "Portfolio", description: "Portfolio construction runs and constraints", keywords: ["allocation", "construction"] },
      { href: "/risk", label: "Risk", description: "Risk policies, decisions and reservations", keywords: ["limits"] },
      { href: "/trade-planner", label: "Trade planner", description: "Position size, stop loss, target gain and costs from your own numbers", keywords: ["position size", "stop", "target", "reward to risk", "calculator"] },
    ],
  },
  {
    id: "paper",
    label: "Paper Trading",
    summary: "Simulated orders, fills and reconciliation; no broker",
    pages: [
      { href: "/paper", label: "Paper OMS", description: "Paper orders, fills and account reconciliation", keywords: ["paper trading", "simulation"] },
    ],
  },
  {
    id: "data-system",
    label: "Data & System",
    summary: "Evidence, data quality, operations and audit",
    pages: [
      { href: "/evidence", label: "Evidence & data", description: "Evidence catalogue and dataset provenance", keywords: ["evidence"] },
      { href: "/data-health", label: "Data health", description: "Data quality assessments and ingestion cadence", keywords: ["quality"] },
      { href: "/features", label: "Features", description: "Feature definitions and point-in-time materializations", keywords: ["feature authority"] },
      { href: "/pit-coverage", label: "PIT coverage", description: "Point-in-time evidence coverage matrix", keywords: ["point in time", "coverage"] },
      { href: "/operations", label: "Operations", description: "Service health, SLOs, incidents and kill switches", keywords: ["sre"] },
      { href: "/audit", label: "Audit", description: "Immutable audit events", keywords: ["log"] },
    ],
  },
];

/** True when ``pathname`` is ``href`` or one of its sub-routes (never a mere string prefix). */
export function routeMatches(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

export type NavLocation = { workspace: Workspace; page: NavPage };

/** The workspace and page a pathname belongs to; ``/`` is the Command Center. */
export function locate(pathname: string): NavLocation | undefined {
  const path = pathname === "/" ? "/dashboard" : pathname;
  for (const workspace of WORKSPACES) {
    const page = workspace.pages.find((item) => routeMatches(path, item.href));
    if (page) return { workspace, page };
  }
  return undefined;
}

/** Every navigable page once, in workspace order. */
export function allPages(): Array<NavPage & { workspace: Workspace }> {
  return WORKSPACES.flatMap((workspace) => workspace.pages.map((page) => ({ ...page, workspace })));
}

/** Command-palette match: every query word must appear in the label, workspace, description or keywords. */
export function pageMatches(page: NavPage & { workspace: Workspace }, query: string): boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  const haystack = [page.label, page.workspace.label, page.description, ...(page.keywords ?? [])].join(" ").toLowerCase();
  return words.every((word) => haystack.includes(word));
}
