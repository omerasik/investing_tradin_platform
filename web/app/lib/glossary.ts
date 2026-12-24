/**
 * Plain-language definitions, in one place: the Learn page lists them and <Term> shows them in
 * context. Definitions describe concepts; where the platform applies one in a specific way, the
 * definition says so.
 */
export type GlossaryEntry = { id: string; term: string; group: GlossaryGroup; definition: string };
export type GlossaryGroup = "Companies" | "Prices and charts" | "Portfolio and risk" | "Strategy testing" | "Data";

export const GLOSSARY_GROUPS: readonly GlossaryGroup[] = ["Companies", "Prices and charts", "Portfolio and risk", "Strategy testing", "Data"];

export const GLOSSARY: readonly GlossaryEntry[] = [
  { id: "fundamentals", term: "Fundamentals", group: "Companies", definition: "The numbers a company reports about its business: revenue, profit, debt, cash. Shown here only with the filing they came from." },
  { id: "pe-ratio", term: "P/E ratio", group: "Companies", definition: "Share price divided by earnings per share: what investors pay for one unit of yearly profit. It has no useful meaning when earnings are negative." },
  { id: "operating-margin", term: "Operating margin", group: "Companies", definition: "The share of revenue left after running the business, before interest and tax." },
  { id: "free-cash-flow", term: "Free cash flow", group: "Companies", definition: "Cash from operations minus spending on equipment and property. It can be positive while profit is negative, and the reverse." },
  { id: "discounted-cash-flow", term: "Discounted cash flow", group: "Companies", definition: "A way to value a company: estimate the cash it will produce in future years and count later cash for less than cash today. The answer depends heavily on the assumptions." },
  { id: "required-return", term: "Required return", group: "Companies", definition: "The yearly return you want for taking the risk of owning a share. A higher one makes future cash worth less today." },
  { id: "market-cap", term: "Market capitalisation", group: "Companies", definition: "Share price times the number of shares: what the market says the whole company is worth." },
  { id: "thesis", term: "Investment thesis", group: "Companies", definition: "A written case for owning something: why, what would prove it wrong and when to review it." },

  { id: "candlestick", term: "Candlestick", group: "Prices and charts", definition: "One time period drawn as a bar: the body spans the open and close, the thin lines reach the high and low." },
  { id: "volume", term: "Volume", group: "Prices and charts", definition: "How much was traded in a period. A move on low volume says less than the same move on high volume." },
  { id: "moving-average", term: "Moving average", group: "Prices and charts", definition: "The average close over the last few periods. It smooths noise and always lags the price." },
  { id: "volatility", term: "Volatility", group: "Prices and charts", definition: "How widely returns vary, usually expressed per year. It measures movement in both directions, not only losses." },
  { id: "liquidity", term: "Liquidity", group: "Prices and charts", definition: "How easily something trades without moving its price. Poor liquidity makes real results worse than a test suggests." },
  { id: "regime", term: "Market regime", group: "Prices and charts", definition: "A model's label for the current type of market, such as trending or volatile. It is an estimate with an uncertainty, and here it can only reduce risk." },

  { id: "cost-basis", term: "Cost basis", group: "Portfolio and risk", definition: "What you paid for a holding, fees included. Portfolios here use the average cost of all your purchases." },
  { id: "realized-pnl", term: "Realised profit or loss", group: "Portfolio and risk", definition: "Locked in by selling. Unrealised profit or loss is what you would lock in at today's price, and it keeps moving." },
  { id: "money-weighted-return", term: "Money-weighted return", group: "Portfolio and risk", definition: "The one steady rate at which the money you paid in would have grown to what you have now. It takes into account when you added or withdrew money, so it describes your result, not the skill of a strategy." },
  { id: "time-weighted-return", term: "Time-weighted return", group: "Portfolio and risk", definition: "How the holdings did, whatever you added or withdrew and when. This is how funds report, so it can be compared with them. Your own money may have done better or worse: the money-weighted return shows that." },
  { id: "allocation", term: "Allocation", group: "Portfolio and risk", definition: "How a portfolio's value is split between holdings." },
  { id: "risk-part", term: "Part of the ups and downs", group: "Portfolio and risk", definition: "How much of a portfolio's movement comes from one holding. A small holding that swings widely can cause more of it than a large calm one. Below zero means that the holding softened the movement." },
  { id: "correlation", term: "Correlation", group: "Portfolio and risk", definition: "How closely two things moved together. 1 means always in step, 0 means no link, \u22121 means always the opposite way. It changes over time and often rises when markets fall." },
  { id: "concentration", term: "Concentration", group: "Portfolio and risk", definition: "How much depends on a few holdings. A high value means one bad outcome hurts the whole portfolio." },
  { id: "drawdown", term: "Drawdown", group: "Portfolio and risk", definition: "The fall from a previous high to a later low. Maximum drawdown is the worst one in the period." },
  { id: "position-size", term: "Position size", group: "Portfolio and risk", definition: "How much you buy. Sizing from the distance to your stop keeps the loss on any one trade known in advance." },
  { id: "r-multiple", term: "R (result in units of risk)", group: "Portfolio and risk", definition: "A trade's result divided by what you would have lost at your stop. 2 means you made twice what you risked, \u22121 means you lost about all of it. It makes small and large trades comparable." },
  { id: "profit-factor", term: "Profit factor", group: "Portfolio and risk", definition: "All money won divided by all money lost. Above 1 the winners paid for the losers. With few trades one lucky trade can decide it." },
  { id: "kill-switch", term: "Emergency stop", group: "Portfolio and risk", definition: "A control that stops new simulated orders at once, also called a kill switch. The dashboard shows its state and cannot change it." },

  { id: "backtest", term: "Backtest", group: "Strategy testing", definition: "Running a strategy's rules over past data. A good result is necessary, not sufficient: rules can fit the past by luck." },
  { id: "overfitting", term: "Overfitting", group: "Strategy testing", definition: "Tuning rules until they fit past noise. The more variants you try, the more likely the best one is luck." },
  { id: "walk-forward", term: "Walk-forward test", group: "Strategy testing", definition: "Choosing settings on one period and testing them on the next, repeatedly, so every result comes from data the choice never saw." },
  { id: "holdout", term: "Holdout", group: "Strategy testing", definition: "Recent data kept unopened until a strategy is final. Looking at it early destroys its value as a test." },
  { id: "sharpe-ratio", term: "Sharpe ratio", group: "Strategy testing", definition: "Average return above a risk-free rate, divided by volatility. It depends on the period and the assumptions, which are always shown with it." },
  { id: "gross-net", term: "Gross and net", group: "Strategy testing", definition: "Gross results ignore trading costs; net results subtract fees, spread and slippage. Many ideas that work gross fail net." },
  { id: "slippage", term: "Slippage", group: "Strategy testing", definition: "The difference between the price you expected and the price you get." },
  { id: "paper-trading", term: "Paper trading", group: "Strategy testing", definition: "Simulated orders against recorded prices. No money moves and no broker is involved." },

  { id: "point-in-time", term: "Point in time", group: "Data", definition: "Using only what was known on the date in question. Later corrections are kept but never leak into an earlier decision." },
  { id: "look-ahead", term: "Look-ahead", group: "Data", definition: "Accidentally using information from the future in a test. It makes results look better than they could have been." },
  { id: "provenance", term: "Provenance", group: "Data", definition: "Where a value came from: source, dataset version and a hash that proves it has not changed." },
  { id: "sealed-dataset", term: "Sealed dataset", group: "Data", definition: "Data stored with a fingerprint and never edited. A correction becomes a new version." },
];

const BY_ID = new Map(GLOSSARY.map((entry) => [entry.id, entry]));

export function glossaryEntry(id: string): GlossaryEntry | undefined {
  return BY_ID.get(id);
}
