/**
 * The product's information architecture: sections, the areas inside them and each area's pages.
 *
 * A section groups areas by what the reader is doing (research, tracking a portfolio, testing a
 * strategy, checking the system). An area is one sidebar entry; when it holds more than one page,
 * the pages are its tabs. Every protected top-level route appears exactly once
 * (scripts/test-ux1-shell.cjs checks this against the route folders), so a new page cannot be
 * orphaned and no destination is listed twice.
 *
 * Pure data and helpers (no React), so the sidebar, the tabs, the breadcrumb and the command
 * palette all read one source. Icons are mapped by area id in the client shell.
 * Navigation grants nothing: every page keeps its own server-side authority reads.
 */
export type AreaId =
  | "home" | "screener" | "instruments" | "valuation" | "charts" | "news" | "theses"
  | "portfolios" | "watchlist" | "trade-planner" | "trade-journal"
  | "strategy-lab" | "backtests" | "paper" | "risk"
  | "data" | "system"
  | "learn" | "settings";

export type NavPage = {
  href: string;
  /** Short tab / palette label. */
  label: string;
  /** One line on what the page holds, shown in the command palette. */
  description: string;
  /** Extra palette search terms (old names, synonyms). */
  keywords?: string[];
};

export type NavArea = {
  id: AreaId;
  label: string;
  /** What the area is for, in the reader's language. */
  summary: string;
  /** The first page is where the sidebar entry leads. */
  pages: NavPage[];
};

export type NavSection = {
  id: "start" | "research" | "portfolio" | "strategies" | "system" | "help";
  /** Null when the entries stand on their own (Home; Learn and Settings in the footer). */
  label: string | null;
  areas: NavArea[];
};

/** An area whose single page carries the area's own name. */
function single(id: AreaId, href: string, label: string, description: string, keywords?: string[]): NavArea {
  return { id, label, summary: description, pages: [{ href, label, description, keywords }] };
}

export const SECTIONS: readonly NavSection[] = [
  {
    id: "start",
    label: null,
    areas: [
      {
        id: "home", label: "Home", summary: "Markets, your portfolios and what needs attention",
        pages: [
          { href: "/dashboard", label: "Home", description: "Markets, your portfolios and what needs attention", keywords: ["dashboard", "command center", "overview", "start"] },
          { href: "/summary", label: "Overview", description: "Pilot, portfolio, research, decisions, problems and how old the data is", keywords: ["daily summary", "alerts", "notifications", "inbox", "today", "report", "jobs"] },
        ],
      },
    ],
  },
  {
    id: "research",
    label: "Research",
    areas: [
      {
        id: "screener", label: "Screener", summary: "Find and compare companies",
        pages: [
          { href: "/instruments/screener", label: "Screener", description: "Filter companies by their reported fundamentals", keywords: ["filter", "stocks", "find", "ideas"] },
          { href: "/instruments/opportunities", label: "Opportunities", description: "Which company to look at first, with what speaks for and against it", keywords: ["ranking", "best stocks", "ideas", "compare", "invest"] },
        ],
      },
      single("instruments", "/instruments", "Instruments", "Every instrument on file, with its company fundamentals", ["symbols", "companies", "ticker", "fundamentals", "instrument workstation"]),
      single("valuation", "/valuation", "Valuation", "What a share is worth under your own assumptions, and what its price assumes", ["dcf", "discounted cash flow", "fair value", "intrinsic value", "reverse dcf", "calculator"]),
      {
        id: "charts", label: "Charts", summary: "Candlestick charts of recorded market history",
        pages: [
          { href: "/chart", label: "Charts", description: "Candlestick charts of recorded market history", keywords: ["market chart", "candles", "ohlc", "price", "technical"] },
          { href: "/chart/compare", label: "Side by side", description: "Up to four charts on one page, for several candle lengths or instruments", keywords: ["multi chart", "layout", "timeframes", "compare", "grid"] },
        ],
      },
      single("news", "/news", "News & events", "Recorded news and company events", ["events", "headlines"]),
      {
        id: "theses", label: "Theses", summary: "Written investment cases and the candidates waiting for review",
        pages: [
          { href: "/investments", label: "Theses", description: "Investment cases with their reviews and evidence", keywords: ["investments", "thesis", "investment case"] },
          { href: "/investments/ideas", label: "Ideas", description: "Your own ideas with an end date, and how often you were right", keywords: ["opportunity", "prediction", "track record", "hypothesis", "outcome", "forecast"] },
          { href: "/investments/portfolios", label: "Portfolio reviews", description: "Long-term portfolios checked against their written limits", keywords: ["investment portfolio", "rebalance", "holdings"] },
          { href: "/opportunities", label: "Review queue", description: "Candidates with the evidence each one still lacks", keywords: ["opportunities", "opportunity review", "candidates"] },
        ],
      },
    ],
  },
  {
    id: "portfolio",
    label: "Portfolio",
    areas: [
      {
        id: "portfolios", label: "Portfolios", summary: "Your holdings, transactions and profit or loss",
        pages: [
          { href: "/portfolios", label: "Portfolios", description: "Your holdings, transactions and profit or loss", keywords: ["holdings", "transactions", "my portfolio", "tracking", "allocation"] },
          { href: "/portfolios/rebalance", label: "Rebalance", description: "What to buy or sell to reach the split you want", keywords: ["target", "contribution", "add money", "allocation", "plan"] },
          { href: "/portfolios/stress", label: "Stress test", description: "What you would lose or gain if prices changed", keywords: ["what if", "crash", "fall", "scenario", "loss", "risk"] },
          { href: "/portfolios/total", label: "All portfolios", description: "What your portfolios are worth together, in one currency", keywords: ["currency", "exchange rate", "fx", "net worth", "total", "combined"] },
        ],
      },
      single("watchlist", "/watchlist", "Watchlist", "Instruments you are following", ["watch list", "or-9", "alerts", "favourites"]),
      {
        id: "trade-planner", label: "Trade planner", summary: "Position size, stop loss, target gain and costs from your own numbers",
        pages: [
          { href: "/trade-planner", label: "Trade planner", description: "Position size, stop loss, target gain and costs from your own numbers", keywords: ["position size", "stop", "target", "reward to risk", "calculator"] },
          { href: "/trade-planner/drawdown", label: "How deep can it fall", description: "Losing streaks and falls of your account at your risk per trade", keywords: ["risk of ruin", "drawdown", "losing streak", "risk per trade", "probability"] },
          { href: "/trade-planner/challenge", label: "Challenge odds", description: "How often your trading would pass a prop firm challenge", keywords: ["prop firm", "funded account", "evaluation", "drawdown", "daily loss", "probability"] },
          { href: "/trade-planner/liquidation", label: "Liquidation price", description: "Where a position on margin would be closed by the venue", keywords: ["margin", "leverage", "futures", "perpetual", "margin call", "liquidated"] },
        ],
      },
      single("trade-journal", "/trade-journal", "Trade journal", "Your own trades, why you made them and what they brought", ["log", "diary", "win rate", "statistics", "profit factor", "review"]),
    ],
  },
  {
    id: "strategies",
    label: "Strategies",
    areas: [
      {
        id: "strategy-lab", label: "Strategy lab", summary: "Define, search and compare trading strategies",
        pages: [
          { href: "/strategy-lab", label: "Studies", description: "Parameter searches, trials, heatmaps and robustness", keywords: ["strategy lab", "explorer", "trials", "heatmap"] },
          { href: "/strategy-lab/builder", label: "Builder", description: "Put rules together and test them on recorded prices", keywords: ["strategy builder", "backtest", "test a strategy", "rules", "create strategy"] },
          { href: "/strategy-lab/markets", label: "Several markets", description: "Test a rotation or a pair with one account on recorded prices", keywords: ["rotation", "relative strength", "momentum", "pair trading", "ranking", "multi market"] },
          { href: "/strategy-lab/saved", label: "Saved tests", description: "What you tried, what came out and why you rejected it", keywords: ["strategy log", "rejected", "history", "saved strategies", "tried"] },
          { href: "/strategy-lab/evaluation", label: "Evaluation rules", description: "Try a saved strategy under the rules of a prop firm", keywords: ["prop firm", "funded account", "challenge", "drawdown", "daily loss", "profit target", "rulebook"] },
          { href: "/strategy-lab/campaigns", label: "Research campaigns", description: "Test many strategy settings at once on invented test markets, and watch the run", keywords: ["campaign", "large scale", "parameters", "screening", "batch"] },
          { href: "/strategy-lab/searches", label: "Searches", description: "What automated searches tried, rejected and left to look at", keywords: ["discovery", "campaign", "alpha", "automated search", "hypotheses", "rejected"] },
          { href: "/strategy-lab/automatic", label: "Automatic search", description: "Strategies that the search made by itself, the best first, and the ones it follows with virtual money", keywords: ["auto", "best strategy", "generate", "discovery", "robot", "ranking"] },
          { href: "/strategy-lab/results", label: "Results", description: "Every research result, side by side, with what it cannot show", keywords: ["research results", "compare strategies", "evidence", "reports", "import"] },
          { href: "/strategy-lab/backtest", label: "History test", description: "Run rules on recorded crypto history with your own costs and money", keywords: ["historical backtest", "binance", "replay", "backtest"] },
          { href: "/strategy-lab/forward", label: "Forward tracking", description: "One fixed rule on new prices with virtual money", keywords: ["paper trading", "virtual money", "forward test", "live test", "momentum", "simulation"] },
          { href: "/terminal", label: "Candidate review", description: "One candidate from evidence to paper readiness", keywords: ["research terminal", "workflow", "compare", "validation", "readiness"] },
          { href: "/strategies", label: "Strategies", description: "Strategy definitions and versions", keywords: ["strategy laboratory"] },
          { href: "/scorecards", label: "Scorecards", description: "Each strategy's measured, assumed and missing metrics", keywords: ["scorecard v2"] },
          { href: "/signals", label: "Signals", description: "Recorded signals and how each one ended", keywords: ["signal explorer"] },
          { href: "/regimes", label: "Regimes", description: "Market regime model runs and their uncertainty", keywords: ["regime engine", "market conditions"] },
          { href: "/campaign-summary", label: "Campaigns", description: "What each research campaign tried and rejected", keywords: ["campaign summary"] },
        ],
      },
      single("backtests", "/backtests", "Backtests", "Recorded backtests, their trades and performance", ["validation", "experiments", "trade explorer", "performance"]),
      single("paper", "/paper", "Paper trading", "Simulated orders, fills and account reconciliation", ["paper oms", "simulation", "orders", "fills"]),
      {
        id: "risk", label: "Risk", summary: "Risk decisions and how allocations were constrained",
        pages: [
          { href: "/risk", label: "Decisions", description: "Risk policies, decisions and reservations", keywords: ["risk", "limits", "portfolio risk"] },
          { href: "/portfolio", label: "Construction", description: "Allocation runs and the limits that reduced them", keywords: ["portfolio construction", "allocation"] },
        ],
      },
    ],
  },
  {
    id: "system",
    label: "System",
    areas: [
      {
        id: "data", label: "Data", summary: "Where data comes from, what is stored and how good it is",
        pages: [
          { href: "/markets", label: "Sources", description: "Data sources and sealed datasets", keywords: ["market data", "datasets", "providers", "market sources"] },
          { href: "/evidence", label: "Recordings", description: "Prices recorded live, public archives and stored files", keywords: ["evidence", "evidence & data", "provenance", "capture"] },
          { href: "/data-health", label: "Quality", description: "Data quality checks and ingestion schedule", keywords: ["data health"] },
          { href: "/pit-coverage", label: "Coverage", description: "What is stored for each instrument and up to when", keywords: ["pit", "point in time"] },
          { href: "/features", label: "Features", description: "Calculated inputs and when each value was known", keywords: ["feature authority"] },
        ],
      },
      {
        id: "system", label: "Status", summary: "Platform health, incidents and the audit log",
        pages: [
          { href: "/system", label: "Overview", description: "State of every part of the platform on one page", keywords: ["status", "capabilities", "command center"] },
          { href: "/operations", label: "Operations", description: "Service health, targets, incidents and kill switches", keywords: ["sre", "slo"] },
          { href: "/audit", label: "Audit log", description: "The permanent record of what happened", keywords: ["log", "history"] },
        ],
      },
    ],
  },
  {
    id: "help",
    label: null,
    areas: [
      single("learn", "/learn", "Learn", "How the platform works, what the labels mean and a glossary", ["help", "guide", "glossary", "documentation", "shortcuts"]),
      single("settings", "/settings", "Settings", "Theme, density and market colours", ["preferences", "appearance", "dark", "light", "theme"]),
    ],
  },
];

/** True when ``pathname`` is ``href`` or one of its sub-routes (never a mere string prefix). */
export function routeMatches(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

export type NavLocation = { section: NavSection; area: NavArea; page: NavPage };

/** Where a pathname belongs; the longest matching route wins, and ``/`` is Home. */
export function locate(pathname: string): NavLocation | undefined {
  const path = pathname === "/" ? "/dashboard" : pathname;
  let best: NavLocation | undefined;
  for (const section of SECTIONS) for (const area of section.areas) for (const page of area.pages) {
    if (routeMatches(path, page.href) && (!best || page.href.length > best.page.href.length)) best = { section, area, page };
  }
  return best;
}

export type PalettePage = NavPage & { area: NavArea };

/** Every navigable page once, in sidebar order. */
export function allPages(): PalettePage[] {
  return SECTIONS.flatMap((section) => section.areas.flatMap((area) => area.pages.map((page) => ({ ...page, area }))));
}

/** Command-palette match: every query word must appear in the label, area, description or keywords. */
export function pageMatches(page: PalettePage, query: string): boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  const haystack = [page.label, page.area.label, page.description, ...(page.keywords ?? [])].join(" ").toLowerCase();
  return words.every((word) => haystack.includes(word));
}
