import React from "react";
import Link from "next/link";
import { DataTable } from "../data-table";
import { StateNotice } from "../ui/panel";
import { ExactValue } from "./exact-value";
import { Timestamp } from "./timestamp";
import {
  PAGE_SIZES, ledgerHref, tradeHref,
  type ExplorerQuery, type TradeLedgerPage, type TradeRow,
} from "../../lib/trade-explorer";

const STATUS_LABEL: Record<string, string> = { CLOSED: "Closed", OPEN_AT_END_OF_DATA: "Open at end of data" };

function Pager({ experimentId, query, page }: { experimentId: string; query: ExplorerQuery; page: TradeLedgerPage }) {
  const { limit, offset, returned, has_more: hasMore } = page.page;
  return (
    <nav className="pagination-container" aria-label="Trade ledger pagination">
      <div className="pagination-info" data-testid="ledger-range">
        {returned > 0
          ? <span>Showing <strong className="tabular-num">{offset + 1}</strong> &ndash; <strong className="tabular-num">{offset + returned}</strong> of <strong className="tabular-num">{page.filtered_count}</strong></span>
          : <span>No records</span>}
      </div>
      <div className="pagination-actions">
        {offset > 0
          ? <Link href={ledgerHref(experimentId, query, { offset: Math.max(0, offset - limit) })} className="pagination-btn" aria-label="Previous page">&larr; Previous</Link>
          : <button type="button" className="pagination-btn" disabled aria-disabled="true">&larr; Previous</button>}
        {hasMore
          ? <Link href={ledgerHref(experimentId, query, { offset: offset + limit })} className="pagination-btn" aria-label="Next page">Next &rarr;</Link>
          : <button type="button" className="pagination-btn" disabled aria-disabled="true">Next &rarr;</button>}
      </div>
    </nav>
  );
}

/** Server-side filters as a plain GET form: the server filters, orders and pages; nothing is filtered here. */
function Filters({ experimentId, query }: { experimentId: string; query: ExplorerQuery }) {
  return (
    <form method="GET" action={`/backtests/${experimentId}/trades`} className="filter-bar" aria-label="Trade ledger filters">
      <div className="filter-groups">
        <div className="filter-item">
          <label htmlFor="ledger-q" className="filter-label">Trade # or bar index</label>
          <input id="ledger-q" name="q" type="search" inputMode="numeric" pattern="[0-9]{1,9}" maxLength={9}
            defaultValue={query.q ?? ""} className="search-field-input" autoComplete="off" placeholder="e.g. 3" />
        </div>
        <div className="filter-item">
          <label htmlFor="ledger-direction" className="filter-label">Direction</label>
          <select id="ledger-direction" name="direction" defaultValue={query.direction ?? ""} className="filter-select">
            <option value="">All</option><option value="LONG">Long</option><option value="SHORT">Short</option>
          </select>
        </div>
        <div className="filter-item">
          <label htmlFor="ledger-status" className="filter-label">Status</label>
          <select id="ledger-status" name="status" defaultValue={query.status ?? ""} className="filter-select">
            <option value="">All</option><option value="CLOSED">Closed</option><option value="OPEN_AT_END_OF_DATA">Open at end of data</option>
          </select>
        </div>
        <div className="filter-item">
          <label htmlFor="ledger-order" className="filter-label">Order</label>
          <select id="ledger-order" name="order" defaultValue={query.order} className="filter-select">
            <option value="asc">Oldest first</option><option value="desc">Newest first</option>
          </select>
        </div>
        <div className="filter-item">
          <label htmlFor="ledger-limit" className="filter-label">Per page</label>
          <select id="ledger-limit" name="limit" defaultValue={String(query.limit)} className="filter-select">
            {PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}
          </select>
        </div>
      </div>
      <div className="filter-actions">
        <button type="submit" className="filter-apply-btn">Apply</button>
        <Link href={`/backtests/${experimentId}/trades`} className="filter-reset-btn">Reset</Link>
      </div>
    </form>
  );
}

function EntryExit({ trade }: { trade: TradeRow }) {
  return (
    <>
      <td><small>bar {trade.entry_bar_index}<br /><Timestamp value={trade.entry_at} /></small></td>
      <td className="r num"><ExactValue exact={trade.entry_price} kind="price" label="entry price" /></td>
      <td>{trade.exit_at ? <small>bar {trade.last_held_bar_index}<br /><Timestamp value={trade.exit_at} /></small> : <small>Not exited: open at end of data</small>}</td>
      <td className="r num">{trade.exit_price ? <ExactValue exact={trade.exit_price} kind="price" label="exit price" /> : <span className="text-fg-subtle">Not realized</span>}</td>
    </>
  );
}

export function LedgerSection({ experimentId, query, ledger }: { experimentId: string; query: ExplorerQuery; ledger: TradeLedgerPage }) {
  return (
    <div data-testid="ledger-section" data-ledger-state={ledger.state}>
      <Filters experimentId={experimentId} query={query} />
      {ledger.state !== "AVAILABLE" ? (
        <StateNotice tone="warning" title="No trade ledger recorded for this experiment">
          {ledger.reason ?? "NOT_RECORDED"}. Nothing is reconstructed or estimated when no ledger was materialized.
        </StateNotice>
      ) : ledger.trades.length === 0 ? (
        <StateNotice tone="neutral" title="No trades match these filters">
          The ledger holds {ledger.trade_count} trade(s); none match. <Link href={`/backtests/${experimentId}/trades`} className="text-accent-fg hover:underline">Reset filters</Link>
        </StateNotice>
      ) : (
        <>
          <div className="ledger-compact"><DataTable caption="Trade ledger" ariaLabel="Trade ledger table (scrollable)">
            <thead>
              <tr>
                <th scope="col">Trade</th><th scope="col">Direction</th><th scope="col">Status</th>
                <th scope="col">Entry (UTC)</th><th scope="col" className="r">Entry price</th>
                <th scope="col">Exit (UTC)</th><th scope="col" className="r">Exit price</th>
                <th scope="col" className="r">Exposure</th><th scope="col" className="r">Net return</th>
              </tr>
            </thead>
            <tbody>
              {ledger.trades.map((trade) => (
                <tr key={trade.trade_index} data-trade-index={trade.trade_index}>
                  <th scope="row" className="num"><Link href={tradeHref(experimentId, trade.trade_index, query)} className="table-link" aria-label={`Open trade ${trade.trade_index}`}>#{trade.trade_index} &rarr;</Link></th>
                  <td>{trade.direction}</td>
                  <td><span className="badge" data-status={trade.status}>{STATUS_LABEL[trade.status] ?? trade.status}</span></td>
                  <EntryExit trade={trade} />
                  <td className="r num"><ExactValue exact={trade.exposure} kind="exposure" label="exposure" /></td>
                  <td className="r num"><ExactValue exact={trade.net_return} kind="percent" label="net return" signed /></td>
                </tr>
              ))}
            </tbody>
          </DataTable></div>
          <Pager experimentId={experimentId} query={query} page={ledger} />
        </>
      )}
    </div>
  );
}
