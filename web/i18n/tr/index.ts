// Every part of the Turkish dictionary. A new part file is added here; scripts/test-i18n.cjs refuses a text in two parts.
import shell from "./00-shell.json";
import home from "./01-home-opportunities.json";
import screener from "./02-screener.json";
import figures from "./03-server-figures.json";
import fundamentals from "./04-fundamentals.json";
import portfolio from "./05-portfolio.json";
import planner from "./06-trade-planner.json";
import auto from "./07-auto-search.json";
import builder from "./08-builder.json";
import audit from "./09-audit-backtests-charts.json";
import data from "./10-data.json";
import instruments from "./11-instruments-theses-learn.json";
import ops from "./12-news-ops-paper-risk.json";
import studies from "./13-risk-strategies-studies.json";
import variants from "./14-variants-today-system.json";
import candidates from "./15-candidates-terminal.json";
import review from "./16-review-paper.json";
import ideas from "./17-charts-challenge-ideas.json";
import tests from "./18-ideas-replay-queue-tests.json";
import watch from "./19-watch-search-backtest.json";
import journal from "./20-journal-valuation-misc.json";
import glossary from "./21-glossary-checks-reasons.json";
import last from "./22-last.json";
import results from "./23-results.json";
import pilot from "./24-pilot.json";
import campaigns from "./25-campaigns.json";

export const TURKISH: Record<string, string> = { ...shell, ...home, ...screener, ...figures, ...fundamentals, ...portfolio, ...planner, ...auto, ...builder, ...audit, ...data, ...instruments, ...ops, ...studies, ...variants, ...candidates, ...review, ...ideas, ...tests, ...watch, ...journal, ...glossary, ...last, ...results, ...pilot, ...campaigns };
