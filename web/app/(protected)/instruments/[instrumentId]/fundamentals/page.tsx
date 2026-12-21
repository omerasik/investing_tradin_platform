import React from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getFundamentalsWorkspace, getWorkspaceContext } from "../../../../lib/data-access";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { StateNotice } from "../../../../components/ui/panel";
import { DemoEvidenceBanner } from "../../../../components/demo-evidence-banner";
import { EvidenceProblem, ExplorerBreadcrumb } from "../../../../components/trade-explorer/explorer-parts";
import { FundamentalsWorkspace } from "../../../../components/fundamentals/fundamentals-workspace";
import { parseFundamentalsQuery, viewReasonText } from "../../../../lib/fundamentals-workspace";

export const dynamic = "force-dynamic";
export const metadata = { title: "Company Fundamentals" };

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
  const result = await getFundamentalsWorkspace(ctx, { instrumentId, asOfDay });
  const view = result.state === "AVAILABLE" ? result.value : undefined;
  const here = `/instruments/${encodeURIComponent(instrumentId)}/fundamentals`;

  return (
    <div className="workspace-container" data-testid="fundamentals-page">
      <ExplorerBreadcrumb steps={[
        { label: "Instruments", href: `/instruments?selected=${encodeURIComponent(instrumentId)}` },
        { label: view?.symbol ?? instrumentId },
        { label: "Fundamentals" },
      ]} />
      <WorkspaceToolbar
        title={`Company Fundamentals${view?.symbol ? ` — ${view.symbol}` : ""}`}
        subtitle="Statement history, growth, margins, balance sheet and cash flow from admitted point-in-time filings. Read-only research evidence."
        status={view ? view.state : result.state}
        asOf={ctx.evidenceTime}
      />
      {view?.synthetic_demo ? <DemoEvidenceBanner message="This is a synthetic DEMO instrument; any figures are fixtures, not company data." /> : null}
      {notices.length > 0 ? (
        <StateNotice tone="warning" title="Some options were ignored" role="note" className="mb-4">
          <ul className="m-0 list-disc pl-4">{notices.map((n) => <li key={n}>{n}</li>)}</ul>
        </StateNotice>
      ) : null}

      {!view ? (
        result.state === "EMPTY"
          ? <EvidenceProblem title="Instrument not found" result={result} retryHref={here} />
          : <EvidenceProblem title="Company fundamentals unavailable" result={result} retryHref={here} />
      ) : view.state === "UNAVAILABLE" ? (
        <div data-testid="fundamentals-unavailable">
          <StateNotice tone="blocked" title="No company fundamentals to show" className="mb-4">
            <p className="m-0" data-testid="unavailable-reason">{viewReasonText(view.reason)} <code>{view.reason}</code></p>
            {view.asset_class === "EQUITY" ? (
              <p className="m-0 mt-2">
                No SEC filings have been admitted for this instrument, so there is nothing to compute. Admitting real filings requires an
                owner-authorized, bounded SEC EDGAR acquisition (declared contact identity and request budget) — see the data source activation packages.
              </p>
            ) : null}
          </StateNotice>
          <FundamentalsWorkspace view={view} basis={basis} asOfDay={asOfDay} />
        </div>
      ) : (
        <FundamentalsWorkspace view={view} basis={basis} asOfDay={asOfDay} />
      )}
      <p className="mt-4 text-2xs"><Link href="/instruments" className="text-accent-fg hover:underline">← Back to instruments</Link></p>
    </div>
  );
}
