import React from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getFundamentalsWorkspace, getPriceAlerts, getSharePriceChart, getWorkspaceContext } from "../../../../lib/data-access";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { StateNotice } from "../../../../components/ui/panel";
import { buttonClass } from "../../../../components/ui/button";
import { DemoEvidenceBanner } from "../../../../components/demo-evidence-banner";
import { EvidenceProblem, ExplorerBreadcrumb } from "../../../../components/trade-explorer/explorer-parts";
import { FundamentalsWorkspace } from "../../../../components/fundamentals/fundamentals-workspace";
import { PriceAlerts } from "../../../../components/price-alerts";
import { SharePricePanel } from "../../../../components/fundamentals/share-price-panel";
import { parseFundamentalsQuery, viewReasonText } from "../../../../lib/fundamentals-workspace";
import { titled } from "../../../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Fundamentals");

const ID = /^(?:[A-Za-z0-9_-]|\.(?!\.)|:){1,240}$/;

export default async function FundamentalsPage({
  params,
  searchParams,
}: {
  params: Promise<{ instrumentId: string }>;
  searchParams?: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { instrumentId: rawId } = await params;
  let instrumentId: string;
  try { instrumentId = decodeURIComponent(rawId); } catch { notFound(); }
  if (!ID.test(instrumentId)) notFound();
  const { basis, asOfDay, notices } = parseFundamentalsQuery((await searchParams) ?? {});
  const ctx = await getWorkspaceContext();
  const [result, prices, alerts] = await Promise.all([
    getFundamentalsWorkspace(ctx, { instrumentId, asOfDay }), getSharePriceChart(ctx, { instrumentId, asOfDay }), getPriceAlerts(ctx)]);
  const view = result.state === "AVAILABLE" ? result.value : undefined;
  const here = `/instruments/${encodeURIComponent(instrumentId)}/fundamentals`;

  const name = view?.symbol ?? instrumentId;

  return (
    <div className="workspace-container" data-testid="fundamentals-page">
      <ExplorerBreadcrumb steps={[
        { label: "Instruments", href: `/instruments?selected=${encodeURIComponent(instrumentId)}` },
        { label: name },
        { label: "Fundamentals" },
      ]} />
      <WorkspaceToolbar title={`${name} fundamentals`} asOf={ctx.evidenceTime}
        subtitle="What the company reported, year by year, and the ratios that follow from it."
        actions={<>
          {view?.state === "AVAILABLE" ? <Link href={`/valuation?instrument=${encodeURIComponent(instrumentId)}`} className={buttonClass()}>Value this company</Link> : null}
          <Link href={`/instruments/screener?compare=${encodeURIComponent(instrumentId)}`} className={buttonClass()}>Compare with others</Link>
        </>} />
      {view?.synthetic_demo ? <DemoEvidenceBanner message="This company was made up to test the platform. Its figures describe no real business." /> : null}
      {notices.length > 0 ? (
        <StateNotice tone="warning" title="Some options were ignored" role="note" className="mb-4">
          <ul className="m-0 list-disc pl-4">{notices.map((n) => <li key={n}>{n}</li>)}</ul>
        </StateNotice>
      ) : null}

      {!view ? (
        <EvidenceProblem title={result.state === "EMPTY" ? "Instrument not found" : "Company fundamentals unavailable"} result={result} retryHref={here} />
      ) : (
        <>
          {view.asset_class === "EQUITY" || view.asset_class === "ETF" ? <SharePricePanel result={prices} /> : null}
          {prices.state === "AVAILABLE" && prices.value.currency !== null && asOfDay === null
            ? <PriceAlerts alerts={alerts?.filter((alert) => alert.instrument_id === instrumentId) ?? null} form={{ instrumentId, currency: prices.value.currency }} /> : null}
          {view.state === "UNAVAILABLE" ? (
            <div data-testid="fundamentals-unavailable" className="mb-4">
              <StateNotice tone="blocked" title="No company figures to show">
                <p className="m-0" data-testid="unavailable-reason" data-reason={view.reason}>{viewReasonText(view.reason)}</p>
                {view.asset_class === "EQUITY" ? (
                  <p className="m-0 mt-2">Figures appear once company filings are loaded from SEC EDGAR, the public US filings database. The owner has to authorize that download first.</p>
                ) : null}
              </StateNotice>
            </div>
          ) : null}
          <FundamentalsWorkspace view={view} basis={basis} asOfDay={asOfDay} />
        </>
      )}
    </div>
  );
}
