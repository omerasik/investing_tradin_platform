import type { AttentionItem, DailySummary } from "../operator-contracts";
import { stopWords } from "./emergency-stop";
import { formatPrice } from "./format-decimal";

/** An entry in the reader's words, with the page that shows its record. */
export type AttentionText = { title: string; detail: string; href: string };

const plain = (code: string) => {
  const words = code.replace(/[_-]+/g, " ").trim().toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
};
const times = (count: number) => (count === 1 ? "once" : `${count} times`);

/** The alerts the platform raises. An unknown code is shown in its own words. */
const ALERT_TITLE: Record<string, string> = {
  PRETRADE_RISK_REJECTED: "The risk check refused paper orders",
  PAPER_EXECUTION_QUALITY_BREACH: "Paper execution missed its quality limits",
  PAPER_SHADOW_DIVERGENCE: "A paper run differs from its shadow run",
  RECONCILIATION_FAILED: "Paper orders and records do not agree",
  THESIS_DRIFT_DETECTED: "A thesis no longer matches its evidence",
  POSTGRES_DEPENDENCY_UNHEALTHY: "The database did not answer a check",
  OPERATIONAL_JOB_EXECUTION_FAILED: "A scheduled job failed earlier",
  OPERATIONAL_JOB_OVERDUE: "A scheduled job was late",
};

export function attentionText(item: AttentionItem): AttentionText {
  switch (item.kind) {
    case "EMERGENCY_STOP":
      return { title: "The emergency stop is on", detail: stopWords(item.subject), href: "/operations#stop" };
    case "INCIDENT_OPEN":
      return { title: "An incident is open", detail: "It stays open until someone records how it was solved", href: `/operations?incident=${encodeURIComponent(item.evidence_id)}` };
    case "JOB_FAILED":
      return { title: "A scheduled job fails", detail: `${plain(item.subject)} failed ${times(item.count)} and has not succeeded since`, href: "/summary" };
    case "JOB_OVERDUE":
      return { title: "A scheduled job is late", detail: `${plain(item.subject)} should have run by now`, href: "/summary" };
    case "DATA_CHECK_BLOCKS": {
      const at = item.subject.indexOf(":");
      return { title: "A data check stops the use of data", detail: at < 0 ? "It covers all data" : `It covers ${item.subject.slice(at + 1)}`, href: "/data-health" };
    }
    case "PRICE_REACHED": {
      const [symbol, direction, level, currency, close] = item.subject.split(" ");
      return { title: `${symbol} reached your price`, detail: `It closed at ${formatPrice(close)} ${currency}; you asked for ${formatPrice(level)} ${direction === "ABOVE" ? "or higher" : "or lower"}`, href: "/watchlist#price-alerts" };
    }
    case "PRICE_ALERTS_NOT_CHECKED":
      return { title: item.count === 1 ? "A price alert could not be checked" : `${item.count} price alerts could not be checked`, detail: `No usable recorded price for ${item.subject.replaceAll(" ", ", ")}`, href: "/watchlist#price-alerts" };
    case "ALERT_OPEN":
      return { title: ALERT_TITLE[item.subject] ?? plain(item.subject), detail: item.count === 1 ? "One alert is open" : `${item.count} alerts are open`, href: "/audit#alerts" };
  }
}

export const RECORDED_TEXT: Record<string, { label: string; href?: string }> = {
  datasets: { label: "Datasets stored", href: "/markets" },
  filings: { label: "Company filings stored", href: "/pit-coverage" },
  data_checks: { label: "Data checks", href: "/data-health" },
  studies: { label: "Strategy studies", href: "/strategy-lab" },
  backtests: { label: "Backtests", href: "/backtests" },
  signals: { label: "Signals", href: "/signals" },
  risk_allowed: { label: "Paper orders allowed by risk", href: "/risk?approved=true" },
  risk_refused: { label: "Paper orders refused by risk", href: "/risk?approved=false" },
  paper_orders: { label: "Paper orders", href: "/paper" },
  portfolio_entries: { label: "Portfolio entries", href: "/portfolios" },
  jobs_succeeded: { label: "Jobs that succeeded" },
  jobs_failed: { label: "Jobs that failed" },
};

export const DATA_AGE_TEXT: Record<string, { label: string; href: string }> = {
  datasets: { label: "Stored datasets", href: "/markets" },
  filings: { label: "Company filings", href: "/pit-coverage" },
  live_prices: { label: "Prices recorded live", href: "/evidence" },
  data_checks: { label: "Data checks", href: "/data-health" },
};

/** Whole days, hours or minutes between two times, rounded down. A time in the future has no age. */
export function ageText(from: string, to: string): string | null {
  const minutes = Math.floor((Date.parse(to) - Date.parse(from)) / 60_000);
  if (!Number.isFinite(minutes) || minutes < 0) return null;
  const [amount, unit] = minutes >= 2880 ? [Math.floor(minutes / 1440), "day"] : minutes >= 120 ? [Math.floor(minutes / 60), "hour"] : [minutes, "minute"];
  return `${amount} ${unit}${amount === 1 ? "" : "s"}`;
}

/** The day before and after. There is no day after the current one. */
export function neighbours(summary: Pick<DailySummary, "day" | "current">): { earlier: string; later: string | null } {
  const shift = (days: number) => new Date(Date.parse(`${summary.day}T00:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10);
  return { earlier: shift(-1), later: summary.current ? null : shift(1) };
}
