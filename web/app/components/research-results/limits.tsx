import React from "react";
import { StateNotice } from "../ui/panel";

/** What is not established about leveraged results here (A-7). */
export const FUTURES_LIMITS = [
  "No verified maintenance margin schedule of the exchange is held. A result is only true while the lowest margin ratio it reports stays above the real requirement.",
  "A stop or target inside a candle may be filled better here than on a real market.",
  "Open positions are not valued at the mark price in every place; the value between trades can differ from the real one.",
  "How Binance liquidates a position has not been confirmed from a primary source.",
];
/** What the calibration of the automatic search found (A-11). */
export const SEARCH_LIMITS = [
  "Its calibration failed for markets whose volatility shifts: false findings there were 9.5 percent, above the accepted limit.",
  "The search in use runs 60 rounds; the calibration ran 8.",
  "The screening step is not calibrated.",
  "It finds weak autocorrelation poorly.",
  "Its confirmation is exploratory. No strategy of this search is a validated candidate.",
];

export function ResearchLimits({ items, title = "Limits of these figures" }: { items: string[]; title?: string }) {
  return items.length === 0 ? null : (
    <StateNotice tone="warning" title={title}>
      <ul className="ui m-0 mt-1 grid list-disc gap-1 pl-4" data-testid="research-limits">
        {items.map((item) => <li key={item}>{item}</li>)}
      </ul>
    </StateNotice>
  );
}
