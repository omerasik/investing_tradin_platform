import React, { Suspense } from "react";
import Link from "next/link";
import { cookies } from "next/headers";
import {
  getAllHistoricalDatasets,
  getChartCandles,
  getChartSeriesCatalog,
  getCommandCenterEvidence,
  getDailySummary,
  getInstrumentDetail,
  getInvestmentThesisDiscovery,
  getPersonalPortfolio,
  getPersonalPortfolios,
  getSharePriceBoard,
  getStrategyLabStudies,
  getWorkspaceContext,
  utc,
  type ChartSeriesRef,
  type WorkspaceContext,
} from "../../lib/data-access";
import { isSyntheticTerminalFixture } from "../../dashboard-config";
import { SharePriceTable, sharePriceSource } from "../../components/share-price-table";
import type { EvidenceResult } from "../../operator-contracts";
import { Intro } from "../../components/home/intro";
import { StatusPill, TONE_CLASS } from "../../components/ui/badge";
import { buttonClass } from "../../components/ui/button";
import { Change } from "../../components/ui/change";
import { Panel } from "../../components/ui/panel";
import { Sparkline } from "../../components/ui/sparkline";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { EVIDENCE_CLASS_LABEL, EVIDENCE_CLASS_SHORT, evidenceClass, type EvidenceClass } from "../../lib/evidence-class";
import { formatPrice, readableTimestamp } from "../../lib/format-decimal";
import { attentionText } from "../../lib/daily-summary";
import { SPARK_DAYS, marketDay, type MarketDay } from "../../lib/home";
import { INTRO_COOKIE, parseIntroHidden } from "../../lib/preferences";
import { WATCHLIST_COOKIE } from "../../lib/research-screener";
import { getWatchlist } from "../../lib/research-screener-data";
import { largestMoves, type SharePriceBoard } from "../../lib/share-price-board";
import { syntheticSeriesPredicate } from "../../lib/series-evidence";
import { statusMeaning } from "../../lib/status-language";
import { cn } from "../../lib/cn";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Home");
export const dynamic = "force-dynamic";

const MARKET_ROWS = 8;
const PORTFOLIO_ROWS = 3;
const WATCH_ROWS = 6;
const RESEARCH_ROWS = 6;
const ATTENTION_ROWS = 6;

const shortDate = (value: string) => new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

const EVIDENCE_TONE: Record<EvidenceClass, keyof typeof TONE_CLASS> = {
  REAL: "positive", SYNTHETIC: "warning", RECOVERED: "blocked", CONFLICT: "negative", UNVERIFIED: "neutral",
};

function EvidenceMark({ kind }: { kind: EvidenceClass }) {
  return (
    <span className={cn("whitespace-nowrap rounded-sm px-1.5 py-0.5 text-xs font-medium", TONE_CLASS[EVIDENCE_TONE[kind]])} title={EVIDENCE_CLASS_LABEL[kind]}>
      {EVIDENCE_CLASS_SHORT[kind]}
    </span>
  );
}

/** A quiet placeholder while one panel's own reads are answered; the rest of the page does not wait. */
function PanelLoading({ title, lines = 3 }: { title: string; lines?: number }) {
  return (
    <Panel title={title} aria-busy="true">
      <div role="status"><span className="sr-only">Loading {title.toLowerCase()}</span>
        {Array.from({ length: lines }, (_, index) => <div key={index} aria-hidden="true" className="mb-3 h-4 rounded-sm bg-surface-2 last:mb-0" />)}
      </div>
    </Panel>
  );
}

type Board = Promise<EvidenceResult<SharePriceBoard>>;
const boardRows = (board: EvidenceResult<SharePriceBoard>) => (board.state === "AVAILABLE" ? board.value.rows : []);

/** The recorded shares and funds. A platform without a price store has nothing to say here; one whose store fails says so. */
async function Shares({ board: reading }: { board: Board }) {
  const board = await reading;
  const chart = board.state === "AVAILABLE" ? board.value : null;
  if (chart?.reason === "SHARE_PRICES_NOT_CONNECTED") return null;
  return (
    <Panel title="Shares and funds" aria-label="Shares and funds" bodyClassName="p-0" description={chart?.rows.length ? `The largest move of the day first. ${sharePriceSource(chart)}` : undefined}>
      {chart?.rows.length ? <SharePriceTable rows={largestMoves(chart.rows)} label="Recorded shares and funds" />
        : <p className="ui m-0 px-4 py-4 text-sm text-fg-muted">{chart?.reason === "NO_RECORDED_SHARE_PRICES" ? "No price of your companies has been recorded yet." : chart ? "The recorded prices cannot be read, or their licence has ended. Record them again." : "Recorded prices could not be read just now."}</p>}
    </Panel>
  );
}

async function Markets({ ctx, board }: { ctx: WorkspaceContext; board: Board }) {
  const [catalog, datasets, shares] = await Promise.all([getChartSeriesCatalog(ctx), getAllHistoricalDatasets(ctx), board]);
  if (catalog.state === "AVAILABLE" && catalog.value.items.length === 0 && boardRows(shares).length > 0) return null; // the shares are the recorded markets
  const items = catalog.state === "AVAILABLE" ? catalog.value.items : [];
  const datasetItems = datasets.state === "AVAILABLE" ? datasets.value.items : [];
  const isSynthetic = syntheticSeriesPredicate(datasetItems, isSyntheticTerminalFixture());
  const shown = items.slice(0, MARKET_ROWS);
  const days = await Promise.all(shown.map(async (item): Promise<MarketDay | null> => {
    if (!item.timeframes.includes("1d")) return null;
    const candles = await getChartCandles(ctx, { manifestHash: item.manifest_hash, timeframe: "1d", limit: SPARK_DAYS + 1 });
    return candles.state === "AVAILABLE" ? marketDay(candles.value.candles) : null;
  }));
  const kindOf = (item: ChartSeriesRef) => {
    const dataset = datasetItems.find((entry) => entry.dataset_version_id === item.dataset_version_id);
    return evidenceClass(dataset?.evidence_classification, isSynthetic(item) || dataset?.synthetic_demo === true);
  };
  return (
    <Panel
      title="Markets"
      aria-label="Markets"
      description="Recorded daily closes. These are not live prices; each row shows the day it was recorded for."
      actions={<Link href="/chart" className="ui text-sm text-accent-fg hover:underline">Open charts</Link>}
      bodyClassName="p-0"
    >
      {shown.length === 0 ? (
        <div className="px-4 py-6 text-sm text-fg-muted">
          {catalog.state === "AVAILABLE"
            ? <>No market history has been recorded yet. <Link href="/markets" className="text-accent-fg">See the data sources</Link> and what each one still needs.</>
            : <>Market history could not be read just now. <Link href="/system" className="text-accent-fg">Check system status</Link></>}
        </div>
      ) : (
        <div className="table-scroll scroll-thin" tabIndex={0} role="region" aria-label="Recorded markets">
          <table className="wt ui wt-pin">
            <thead>
              <tr>
                <th scope="col">Instrument</th>
                <th scope="col" className="r">Last close</th>
                <th scope="col" className="r">1 day</th>
                <th scope="col">Trend</th>
                <th scope="col">Recorded for</th>
                <th scope="col">Data</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((item, index) => {
                const day = days[index];
                const name = item.instrument ?? item.label;
                return (
                  <tr key={item.manifest_hash}>
                    <th scope="row" className="whitespace-nowrap">
                      <Link href={`/chart?series=${encodeURIComponent(item.manifest_hash)}`} className="ui text-fg hover:text-accent-fg hover:underline">{name}</Link>
                    </th>
                    <td className="r whitespace-nowrap" title={day?.close}>{day ? formatPrice(day.close) : <span className="text-fg-subtle">No daily bars</span>}</td>
                    <td className="r">{day ? <Change fraction={day.change} missing="No prior day" /> : null}</td>
                    <td className="text-fg-muted">
                      {day ? (
                        <span className="flex items-center gap-2.5">
                          <Sparkline values={day.spark} label={`${name}: shape of the last ${day.spark.length} days of recorded closes`} width={96} />
                          <span className="whitespace-nowrap text-xs text-fg-subtle">{day.spark.length}d</span>
                        </span>
                      ) : null}
                    </td>
                    <td className="whitespace-nowrap text-fg-muted">{day ? <time dateTime={day.closedAt} title={utc(day.closedAt)}>{readableTimestamp(day.closedAt)?.text ?? utc(day.closedAt)}</time> : null}</td>
                    <td><EvidenceMark kind={kindOf(item)} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {items.length > shown.length ? (
        <p className="ui m-0 border-t border-line-subtle px-4 py-2 text-xs text-fg-subtle">
          Showing {shown.length} of {items.length} recorded series. <Link href="/chart" className="text-accent-fg">See all</Link>
        </p>
      ) : null}
    </Panel>
  );
}

async function Portfolios({ ctx }: { ctx: WorkspaceContext }) {
  const list = await getPersonalPortfolios(ctx);
  const summaries = list.state === "AVAILABLE" ? list.value : [];
  const views = await Promise.all(summaries.slice(0, PORTFOLIO_ROWS).map((item) => getPersonalPortfolio(ctx, item.portfolio_id)));
  return (
    <Panel title="Your portfolios" aria-label="Your portfolios" bodyClassName="p-0"
      actions={summaries.length ? <Link href="/portfolios" className="ui text-sm text-accent-fg hover:underline">{summaries.length > PORTFOLIO_ROWS ? `All ${summaries.length}` : "Open portfolios"}</Link> : undefined}>
      {list.state !== "AVAILABLE" ? (
        <p className="ui m-0 px-4 py-4 text-sm text-fg-muted">Portfolios could not be read just now. The failed read changed nothing.</p>
      ) : summaries.length === 0 ? (
        <div className="px-4 py-4">
          <p className="ui m-0 mb-3 text-sm text-fg-muted">Record what you own to see cost, profit or loss and how concentrated you are.</p>
          <Link href="/portfolios" className={buttonClass({ variant: "secondary" })}>Create a portfolio</Link>
        </div>
      ) : (
        <ul className="ui m-0 list-none divide-y divide-line-subtle p-0">
          {summaries.slice(0, PORTFOLIO_ROWS).map((item, index) => {
            const view = views[index];
            const snapshot = view.state === "AVAILABLE" ? view.value.snapshot : null;
            const missing = snapshot?.unvalued_instruments.length ?? 0;
            return (
              <li key={item.portfolio_id}>
                <Link href={`/portfolios?selected=${encodeURIComponent(item.portfolio_id)}`} className="ui flex items-baseline justify-between gap-3 px-4 py-2.5 hover:bg-surface-2">
                  <span className="min-w-0 truncate text-sm font-medium text-fg">{item.name}</span>
                  <span className="shrink-0 text-right text-sm">
                    {snapshot?.total_value
                      ? <span className="num text-fg" title={snapshot.total_value}>{formatPrice(snapshot.total_value)} {item.base_currency}</span>
                      : <span className="text-fg-subtle">{snapshot ? `${missing} ${missing === 1 ? "price" : "prices"} to enter` : "Could not be read"}</span>}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

/** The saved list; while it cannot be read, the stars kept in this browser. */
async function Watchlist({ ctx, cookie, board }: { ctx: WorkspaceContext; cookie: string | undefined; board: Board }) {
  const ids = (await getWatchlist(ctx, cookie)).ids;
  const shown = ids.slice(0, WATCH_ROWS);
  const [prices, ...details] = await Promise.all([board, ...shown.map((id) => getInstrumentDetail(ctx, id))]);
  const priced = new Map(boardRows(prices).map((row) => [row.instrument_id, row]));
  return (
    <Panel title="Watchlist" aria-label="Watchlist" bodyClassName="p-0"
      actions={ids.length ? <Link href="/watchlist" className="ui text-sm text-accent-fg hover:underline">Open watchlist</Link> : undefined}>
      {ids.length === 0 ? (
        <p className="ui m-0 px-4 py-4 text-sm text-fg-muted">
          Nothing here yet. Press the star beside a company in the <Link href="/instruments/screener" className="text-accent-fg">screener</Link> to follow it.
        </p>
      ) : (
        <ul className="ui m-0 list-none divide-y divide-line-subtle p-0">
          {shown.map((id, index) => {
            const detail = details[index];
            const row = priced.get(id);
            const symbol = detail.state === "AVAILABLE" ? detail.value.canonical_symbol : row?.symbol ?? id;
            return (
              <li key={id}>
                <Link href={`/instruments/${encodeURIComponent(id)}/fundamentals`} className="ui flex items-baseline justify-between gap-3 px-4 py-2.5 text-sm hover:bg-surface-2">
                  <span className="truncate font-medium text-fg">{symbol}</span>
                  {row ? (
                    <span className="flex shrink-0 items-baseline gap-3" title={`Close of ${shortDate(row.day)}`}>
                      <span className="num text-fg">{formatPrice(row.close)} {row.currency}</span><Change fraction={row.day_change} missing="" />
                    </span>
                  ) : <span className="shrink-0 text-xs text-fg-subtle">{detail.state === "AVAILABLE" ? detail.value.venue : "Could not be read"}</span>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

/** The newest strategy studies and theses: where the reader's own work left off. */
async function RecentResearch({ ctx }: { ctx: WorkspaceContext }) {
  const [studies, theses] = await Promise.all([getStrategyLabStudies(ctx, { limit: RESEARCH_ROWS }), getInvestmentThesisDiscovery(ctx)]);
  const studyItems = studies.state === "AVAILABLE" ? studies.value.items : [];
  const thesisItems = theses.state === "AVAILABLE" ? theses.value.items : [];
  const rows = [
    ...studyItems.map((item) => ({
      key: item.study_id, at: item.registered_at, kind: "Strategy study", title: item.label,
      note: `${item.result_count} of ${item.planned_trial_count} variants tested`, href: `/strategy-lab?study=${encodeURIComponent(item.study_id)}`,
    })),
    ...thesisItems.map((item) => ({
      key: item.thesis_id, at: item.as_of, kind: "Thesis", title: item.canonical_symbol ?? item.instrument_id,
      note: statusMeaning(item.review_state ?? item.status).label, href: `/investments?thesis=${encodeURIComponent(item.thesis_id)}`,
    })),
  ].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, RESEARCH_ROWS);
  const unread = [studies.state !== "AVAILABLE" ? "strategy studies" : null, theses.state !== "AVAILABLE" ? "theses" : null].filter(Boolean);
  return (
    <Panel title="Recent research" aria-label="Recent research" bodyClassName="p-0"
      actions={<Link href="/strategy-lab" className="ui text-sm text-accent-fg hover:underline">Strategy lab</Link>}>
      {rows.length ? (
        <ul className="ui m-0 list-none divide-y divide-line-subtle p-0">
          {rows.map((row) => (
            <li key={row.key}>
              <Link href={row.href} className="ui grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 gap-y-0.5 px-4 py-2.5 hover:bg-surface-2 sm:grid-cols-[minmax(0,1fr)_190px_96px]">
                <span className="min-w-0 truncate text-sm font-medium text-fg">{row.title}</span>
                <span className="col-start-1 row-start-2 truncate text-xs text-fg-subtle sm:col-start-2 sm:row-start-1">{row.kind} · {row.note}</span>
                <time className="num text-right text-xs text-fg-subtle" dateTime={row.at} title={utc(row.at)}>{shortDate(row.at)}</time>
              </Link>
            </li>
          ))}
        </ul>
      ) : unread.length === 0 ? (
        <p className="ui m-0 px-4 py-4 text-sm text-fg-muted">No studies or theses yet. Start in the <Link href="/strategy-lab" className="text-accent-fg">strategy lab</Link>.</p>
      ) : null}
      {unread.length ? <p className="ui m-0 border-t border-line-subtle px-4 py-3 text-sm text-fg-muted first:border-0">Could not read {unread.join(" or ")} just now.</p> : null}
    </Panel>
  );
}

/** What the reader should act on. An unread source is named, so silence is never mistaken for "all clear". */
async function Attention({ ctx }: { ctx: WorkspaceContext }) {
  const [summary, command] = await Promise.all([getDailySummary(ctx), getCommandCenterEvidence(ctx)]);
  const items: { key: string; text: string; href: string }[] = [];
  const attention = summary.state === "AVAILABLE" ? summary.value.attention ?? [] : [];
  for (const item of attention) {
    const words = attentionText(item);
    items.push({ key: item.key, text: `${words.title}: ${words.detail.charAt(0).toLowerCase()}${words.detail.slice(1)}`, href: words.href });
  }
  if (command.state === "AVAILABLE") for (const entry of command.value.states) {
    const kind = statusMeaning(entry.status).kind;
    if (kind === "error" || kind === "stale") items.push({ key: entry.id, text: `${entry.id.replaceAll("-", " ")}: ${statusMeaning(entry.status).label.toLowerCase()}`, href: "/system" });
  }
  const shown = items.slice(0, ATTENTION_ROWS);
  const storage = command.state === "AVAILABLE" ? command.value.states.find((entry) => entry.id === "database-authority") : undefined;
  const unread = [summary.state !== "AVAILABLE" ? "alerts" : null, command.state !== "AVAILABLE" ? "platform status" : null].filter(Boolean);
  return (
    <Panel title="Needs attention" aria-label="Needs attention" bodyClassName="p-0"
      actions={<Link href="/summary" className="ui text-sm text-accent-fg hover:underline">Daily summary</Link>}>
      {items.length ? (
        <ul className="ui m-0 list-none divide-y divide-line-subtle p-0">
          {shown.map((item) => (
            <li key={item.key}>
              <Link href={item.href} className="ui flex items-center gap-2.5 px-4 py-2.5 text-sm text-fg hover:bg-surface-2">
                <span aria-hidden="true" className="size-[7px] shrink-0 rounded-full bg-warning" />
                <span className="first-letter:uppercase">{item.text}</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : unread.length === 0 ? <p className="ui m-0 px-4 py-4 text-sm text-fg-muted">Nothing needs you right now.</p> : null}
      {items.length > shown.length ? <p className="ui m-0 border-t border-line-subtle px-4 py-2.5 text-sm text-fg-muted">{items.length - shown.length} more in the <Link href="/summary" className="text-accent-fg">daily summary</Link>.</p> : null}
      {unread.length ? <p className="ui m-0 px-4 py-3 text-sm text-fg-muted">Could not check {unread.join(" or ")}.</p> : null}
      {storage ? (
        <p className="ui m-0 flex items-center justify-between gap-3 border-t border-line-subtle px-4 py-2 text-xs text-fg-subtle">
          Storage <StatusPill status={storage.status} className="text-xs text-fg-muted" />
        </p>
      ) : null}
    </Panel>
  );
}

export default async function HomePage() {
  const [ctx, store] = await Promise.all([getWorkspaceContext(), cookies()]);
  const board = getSharePriceBoard(ctx);
  return (
    <>
      <WorkspaceToolbar title="Home" asOf={ctx.evidenceTime} />
      <Intro initiallyHidden={parseIntroHidden(store.get(INTRO_COOKIE)?.value)} />
      <div className="ui grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="grid min-w-0 gap-5">
          <Suspense fallback={<PanelLoading title="Shares and funds" lines={5} />}><Shares board={board} /></Suspense>
          <Suspense fallback={<PanelLoading title="Markets" lines={5} />}><Markets ctx={ctx} board={board} /></Suspense>
          <Suspense fallback={<PanelLoading title="Recent research" />}><RecentResearch ctx={ctx} /></Suspense>
        </div>
        <div className="grid min-w-0 gap-5 md:grid-cols-2 xl:grid-cols-1">
          <Suspense fallback={<PanelLoading title="Your portfolios" />}><Portfolios ctx={ctx} /></Suspense>
          <Suspense fallback={<PanelLoading title="Watchlist" />}><Watchlist ctx={ctx} cookie={store.get(WATCHLIST_COOKIE)?.value} board={board} /></Suspense>
          <Suspense fallback={<PanelLoading title="Needs attention" lines={2} />}><Attention ctx={ctx} /></Suspense>
        </div>
      </div>
    </>
  );
}
