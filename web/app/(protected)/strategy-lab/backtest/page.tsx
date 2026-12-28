import React from "react";
import { BacktestFormView } from "../../../components/research-results/backtest-form";
import { ResearchLimits } from "../../../components/research-results/limits";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getBacktestOffer, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("History test");
export const dynamic = "force-dynamic";

/** Rules on recorded crypto history, with the engine the research trials use. */
export default async function BacktestPage() {
  const ctx = await getWorkspaceContext();
  const offer = await getBacktestOffer(ctx);
  return (
    <div className="workspace-container" data-testid="backtest-page">
      <WorkspaceToolbar title="History test" subtitle="Run rules on recorded crypto history. A replay of the past is not a forecast." asOf={ctx.evidenceTime} />
      {offer.state !== "AVAILABLE" ? <StateNotice tone="warning" title="History tests are unavailable" role="status">{unreadText(offer)}</StateNotice> : (
        <div className="grid gap-4">
          {offer.value.synthetic ? <StateNotice tone="warning" title="These are invented test files">No figure here says anything about a real market.</StateNotice> : null}
          <ResearchLimits items={offer.value.limitations} />
          {offer.value.connected && offer.value.ready && offer.value.markets.length ? <BacktestFormView offer={offer.value} /> : (
            <StateNotice title="No price history is stored on this computer yet">
              <p className="ui m-0">Download it once with this command in the project folder, then open this page again:</p>
              <pre className="ui m-0 mt-1 overflow-x-auto text-2xs" translate="no">python scripts/binance_history.py download --symbol BTCUSDT --first 2020-01 --last 2026-07</pre>
            </StateNotice>
          )}
        </div>
      )}
    </div>
  );
}
