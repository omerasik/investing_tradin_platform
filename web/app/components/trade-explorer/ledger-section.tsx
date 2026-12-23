import React from "react";
import Link from "next/link";
import { Missing } from "../browse";
import { DataTable } from "../data-table";
import { StatusPill } from "../ui/badge";
import { buttonClass } from "../ui/button";
import { StateNotice } from "../ui/panel";
import { reasonText } from "../../lib/research-reasons";
import {
  PAGE_SIZES, durationText, explorerHref, ledgerHref, tradeHref,
  type ExplorerQuery, type TradeDirection, type TradeLedgerPage,
} from "../../lib/trade-explorer";
import { ExactValue } from "./exact-value";
import { Timestamp } from "./timestamp";

export const DIRECTION_WORD: Record<TradeDirection, string> = { LONG: "Long", SHORT: "Short" };
const FIELD = "ui h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-sm text-fg";
const LABEL = "ui grid min-w-0 gap-1 text-xs text-fg-muted";

function Pager({ experimentId, query, page }: { experimentId: string; query: ExplorerQuery; page: TradeLedgerPage }) {
  const { limit, offset, returned, has_more: hasMore } = page.page;
  return (
    <nav className="ui mt-3 flex flex-wrap items-center justify-between gap-3" aria-label="Trade pages">
      <span className="num text-sm text-fg-muted" data-testid="ledger-range">
        Trades {offset + 1} to {offset + returned} of {page.filtered_count}
      </span>
      {offset > 0 || hasMore ? (
        <span className="flex gap-2">
          {offset > 0 ? <Link scroll={false} href={ledgerHref(experimentId, query, { offset: Math.max(0, offset - limit) })} className={buttonClass()}>Previous page</Link> : null}
          {hasMore ? <Link scroll={false} href={ledgerHref(experimentId, query, { offset: offset + limit })} className={buttonClass()}>Next page</Link> : null}
        </span>
      ) : null}
    </nav>
  );
}

/** Server-side filters as a plain GET form: the server filters, orders and pages; nothing is filtered here. */
function Filters({ experimentId, query }: { experimentId: string; query: ExplorerQuery }) {
  const selects = [
    { name: "direction", label: "Direction", value: query.direction ?? "", options: [["", "All"], ["LONG", "Long"], ["SHORT", "Short"]] },
    { name: "status", label: "Status", value: query.status ?? "", options: [["", "All"], ["CLOSED", "Closed"], ["OPEN_AT_END_OF_DATA", "Still open at the end"]] },
    { name: "order", label: "Order", value: query.order, options: [["asc", "Oldest first"], ["desc", "Newest first"]] },
    { name: "limit", label: "Per page", value: String(query.limit), options: PAGE_SIZES.map((size) => [String(size), String(size)]) },
  ];
  return (
    <form method="GET" action={`/backtests/${experimentId}/trades`} className="ui mb-4 grid grid-cols-2 items-end gap-3 sm:flex sm:flex-wrap" aria-label="Trade filters">
      <input type="hidden" name="view" value="trades" />
      <label className={`${LABEL} col-span-2 sm:w-40`}>Trade or bar number
        <input name="q" type="search" inputMode="numeric" pattern="[0-9]{1,9}" maxLength={9} defaultValue={query.q ?? ""} autoComplete="off" className={FIELD} />
      </label>
      {selects.map((select) => (
        <label key={select.name} className={LABEL}>{select.label}
          <select name={select.name} defaultValue={select.value} className={FIELD}>
            {select.options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      ))}
      <span className="col-span-2 flex gap-2">
        <button type="submit" className={buttonClass()}>Apply</button>
        <Link href={explorerHref(experimentId, "trades")} className={buttonClass({ variant: "ghost" })}>Reset</Link>
      </span>
    </form>
  );
}

export function LedgerSection({ experimentId, query, ledger }: { experimentId: string; query: ExplorerQuery; ledger: TradeLedgerPage }) {
  if (ledger.state !== "AVAILABLE") {
    return (
      <div data-testid="ledger-section" data-ledger-state={ledger.state}>
        <StateNotice tone="warning" title="No trades are saved for this backtest">
          <span title={ledger.reason ?? undefined}>{ledger.reason ? reasonText(ledger.reason) : "Nothing is rebuilt or estimated afterwards."}</span>
        </StateNotice>
      </div>
    );
  }
  return (
    <div data-testid="ledger-section" data-ledger-state={ledger.state}>
      <Filters experimentId={experimentId} query={query} />
      {ledger.trades.length === 0 ? (
        <StateNotice title={ledger.trade_count === 0 ? "The strategy never opened a position" : "No trade matches these filters"}>
          {ledger.trade_count === 0 ? "The backtest ran, but its rules never asked for a position."
            : <>The backtest has {ledger.trade_count} trades. <Link href={explorerHref(experimentId, "trades")} className="text-accent-fg hover:underline">Show all of them</Link></>}
        </StateNotice>
      ) : (
        <>
          <DataTable caption="Trades" captionHidden ariaLabel="Trades" className="mb-0">
            <thead>
              <tr>
                <th scope="col">Trade</th><th scope="col">Direction</th>
                <th scope="col">Opened (UTC)</th><th scope="col" className="r">Price</th>
                <th scope="col">Closed (UTC)</th><th scope="col" className="r">Price</th>
                <th scope="col">Held</th><th scope="col" className="r">Share of equity</th><th scope="col" className="r">Result after costs</th>
              </tr>
            </thead>
            <tbody>
              {ledger.trades.map((trade) => (
                <tr key={trade.trade_index} data-trade-index={trade.trade_index} data-status={trade.status} data-direction={trade.direction}>
                  <th scope="row" className="num"><Link href={tradeHref(experimentId, trade.trade_index, query)} aria-label={`Open trade #${trade.trade_index}`} className="inline-flex min-h-6 items-center text-accent-fg hover:underline">#{trade.trade_index}</Link></th>
                  <td>{DIRECTION_WORD[trade.direction] ?? trade.direction}</td>
                  <td title={`Bar ${trade.entry_bar_index}`}><Timestamp value={trade.entry_at} /></td>
                  <td className="r num"><ExactValue exact={trade.entry_price} kind="price" label="opening price" /></td>
                  <td title={`Bar ${trade.last_held_bar_index}`}>{trade.exit_at ? <Timestamp value={trade.exit_at} /> : <StatusPill status={trade.status} label="Still open" tone="accent" />}</td>
                  <td className="r num">{trade.exit_price ? <ExactValue exact={trade.exit_price} kind="price" label="closing price" /> : <Missing>None yet</Missing>}</td>
                  <td className="num">{durationText(trade.holding_seconds) ?? <Missing />}</td>
                  <td className="r num"><ExactValue exact={trade.exposure} kind="share" label="share of equity" /></td>
                  <td className="r num"><ExactValue exact={trade.net_return} kind="percent" label="net return" signed /></td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <Pager experimentId={experimentId} query={query} page={ledger} />
        </>
      )}
      <p className="ui m-0 mt-3 max-w-[80ch] text-xs text-fg-muted">
        A trade is one stretch with the same position size. Changing the size starts a new trade. A negative share means the strategy sold short. Results are measured against the whole value of the strategy, not the position alone.
      </p>
    </div>
  );
}
