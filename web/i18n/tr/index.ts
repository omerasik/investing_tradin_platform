// Every part of the Turkish dictionary. A new part file is added here; scripts/test-i18n.cjs refuses a text in two parts.
import shell from "./00-shell.json";
import home from "./01-home-opportunities.json";
import screener from "./02-screener.json";
import figures from "./03-server-figures.json";
import fundamentals from "./04-fundamentals.json";
import portfolio from "./05-portfolio.json";
import planner from "./06-trade-planner.json";
import auto from "./07-auto-search.json";

export const TURKISH: Record<string, string> = { ...shell, ...home, ...screener, ...figures, ...fundamentals, ...portfolio, ...planner, ...auto };
