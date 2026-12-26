import React from "react";
import Link from "next/link";
import { getCombinedPortfolios, getPersonalPortfolios, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { CombinedTable } from "../../../components/personal-portfolio/combined-table";
import { FILTER_FIELD, FILTER_INPUT, FILTER_LABEL } from "../../../components/filter-bar";
import { buttonClass } from "../../../components/ui/button";
import { Panel, StateNotice, TechnicalDetails } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { CURRENCY, usualCurrency, type CombinedPortfolios } from "../../../lib/combined-portfolios";
import { formatRatio, readableTimestamp } from "../../../lib/format-decimal";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("All portfolios");
export const dynamic = "force-dynamic";

const day = (value: string) => readableTimestamp(`${value}T00:00:00Z`)?.text ?? value;

function Total({ combined }: { combined: CombinedPortfolios }) {
  const unpriced = combined.rows.filter((row) => row.own_value === null).length;
  const needs = [
    combined.missing_rates.length ? `the rate for ${combined.missing_rates.join(" and ")}` : null,
    unpriced ? `prices in ${unpriced === 1 ? "one portfolio" : `${unpriced} portfolios`}` : null,
  ].filter(Boolean).join(" and ");
  const { oldest_day: oldest, newest_day: newest } = combined;
  return (
    <section aria-label="Total" data-testid="combined-total" className="ui mb-5 rounded-lg border border-line bg-surface px-5 py-4">
      <p className="ui m-0 text-sm text-fg-muted">Total value of {combined.rows.length === 1 ? "your portfolio" : `your ${combined.rows.length} portfolios`}</p>
      {combined.total_value !== null ? (
        <p className="ui num m-0 mt-1 text-2xl font-semibold text-fg" title={combined.total_value}>{formatRatio(combined.total_value)} <span className="text-base font-medium text-fg-muted">{combined.currency}</span></p>
      ) : <p className="ui m-0 mt-1 text-lg font-semibold text-fg">Needs {needs}</p>}
      <p className="ui m-0 mt-2 text-xs text-fg-muted">
        {oldest && newest ? (oldest === newest ? `Prices and rates of ${day(oldest)}. ` : `Prices and rates of ${day(oldest)} to ${day(newest)}. `) : ""}
        You entered them; they are not market-verified.
      </p>
    </section>
  );
}

/** What all portfolios are worth in one currency. A part that is missing blocks the total. */
export default async function AllPortfoliosPage({ searchParams }: { searchParams?: Promise<{ currency?: string }> }) {
  const asked = (await searchParams)?.currency?.trim().toUpperCase();
  const ctx = await getWorkspaceContext();
  const list = await getPersonalPortfolios(ctx);
  const own = list.state === "AVAILABLE" ? list.value.map((item) => item.base_currency) : [];
  const currency = asked && CURRENCY.test(asked) ? asked : usualCurrency(own);
  const result = own.length && currency ? await getCombinedPortfolios(ctx, currency) : undefined;
  const combined = result?.state === "AVAILABLE" ? result.value : undefined;
  return (
    <div className="workspace-container" data-testid="combined-page">
      <WorkspaceToolbar title="All portfolios" subtitle="What your portfolios are worth together, in one currency." asOf={ctx.evidenceTime} />
      {list.state !== "AVAILABLE" && list.state !== "EMPTY" ? (
        <StateNotice tone="warning" title="Your portfolios could not be read" role="status">{unreadText(list)} Nothing was changed.</StateNotice>
      ) : own.length === 0 ? (
        <Panel title="No portfolio yet"><p className="ui m-0 mb-3 text-sm text-fg-muted">Create a portfolio first. The total appears here.</p><Link href="/portfolios" className={buttonClass({ variant: "primary" })}>Create a portfolio</Link></Panel>
      ) : (
        <>
          <form method="get" className="mb-5 flex flex-wrap items-end gap-3">
            <label className={FILTER_FIELD}><span className={FILTER_LABEL}>Show in</span>
              <input name="currency" list="own-currencies" className={FILTER_INPUT} defaultValue={currency ?? ""} maxLength={3} pattern="[A-Za-z]{3}" title="Three letters, such as USD" required />
            </label>
            <datalist id="own-currencies">{[...new Set(own)].map((code) => <option key={code} value={code} />)}</datalist>
            <button type="submit" className={buttonClass()}>Show</button>
          </form>
          {combined ? (
            <>
              <Total combined={combined} />
              <Panel title="Portfolios" bodyClassName="p-0"><CombinedTable key={combined.currency} combined={combined} today={ctx.evidenceTime.slice(0, 10)} /></Panel>
              <div className="mt-5">
                <TechnicalDetails summary="How this is worked out, and what is missing">
                  <ul className="m-0 flex list-disc flex-col gap-1 pl-4">
                    <li>Each portfolio keeps its own currency. Only its total value is converted, and nothing in it changes.</li>
                    <li>The newest rate between the two currencies is used, in either direction. A rate is never worked out through a third currency.</li>
                    <li>To correct a rate, save another one for the same date. The last one counts and the earlier one stays on record.</li>
                    <li>A gain or loss in {combined.currency} is not shown. It would need the rate of every day on which you added or took out money.</li>
                  </ul>
                  <p className="mb-0 mt-2 text-xs">Method <code>{combined.version}</code></p>
                </TechnicalDetails>
              </div>
            </>
          ) : <StateNotice tone="warning" title="The total could not be read" role="status">{result ? unreadText(result) : null} Nothing was changed. Reload the page to try again.</StateNotice>}
        </>
      )}
    </div>
  );
}
