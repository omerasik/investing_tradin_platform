import React from "react";
import Link from "next/link";
import {
  getAutoSearch,
  getCampaignWorkspace,
  getForwardTracking,
  getIdeaLog,
  getInvestmentThesisDiscovery,
  getPersonalPortfolio,
  getPersonalPortfolios,
  type WorkspaceContext,
} from "../../lib/data-access";
import { runWords } from "../../lib/auto-search";
import { STATE_NAMES, type CampaignState } from "../../lib/campaigns";
import { formatPrice, formatShare, readableTimestamp } from "../../lib/format-decimal";
import { PILOT_STATUS } from "../forward-tracking/pilot-panel";
import { Panel } from "../ui/panel";

/**
 * Where the work stands today, one panel for each question: the pilot, what is owned, what is being researched and what
 * waits for the reader. A source that cannot be read is named in its panel; it never looks like "nothing to do".
 */

const SHOWN = 3;
/** A campaign that is finished or was given up no longer runs and waits for nobody. */
const OPEN_CAMPAIGNS: CampaignState[] = ["QUEUED", "STARTING", "RUNNING", "PAUSED", "INTERRUPTED", "FAILED"];

const day = (value: string) => readableTimestamp(`${value}T00:00:00Z`)?.text.split(",")[0] ?? value;
const Quiet = ({ children }: { children: React.ReactNode }) => <p className="ui m-0 text-sm text-fg-muted">{children}</p>;
const More = ({ href, children }: { href: string; children: React.ReactNode }) => <Link href={href} className="ui text-sm text-accent-fg hover:underline">{children}</Link>;

async function Pilot({ ctx }: { ctx: WorkspaceContext }) {
  const tracking = await getForwardTracking(ctx);
  const pilot = tracking.state === "AVAILABLE" ? tracking.value.pilot : null;
  const through = pilot?.report?.data_through;
  const account = pilot?.report?.account;
  const hosted = tracking.state === "AVAILABLE" ? tracking.value.hosted : null;
  return (
    <Panel title="30-day pilot" aria-label="30-day pilot" actions={<More href="/strategy-lab/forward">Open the pilot</More>}>
      {!pilot ? <Quiet>The pilot could not be read just now.</Quiet> : (
        <div className="ui grid gap-1 text-sm">
          <p className="m-0 font-semibold text-fg">{PILOT_STATUS[pilot.status].title}</p>
          <Quiet>{PILOT_STATUS[pilot.status].text}</Quiet>
          {through ? <Quiet>{`Prices up to ${day(through)}.`}</Quiet> : null}
          {account ? <Quiet>{`Result of the virtual account: ${formatShare(account.net_return)}`}</Quiet> : null}
          {hosted && (hosted.stale || hosted.problem !== null) ? <p className="m-0 text-warning-fg">The daily job needs a look.</p> : null}
        </div>
      )}
    </Panel>
  );
}

async function Portfolio({ ctx }: { ctx: WorkspaceContext }) {
  const list = await getPersonalPortfolios(ctx);
  const all = list.state === "AVAILABLE" ? list.value : [];
  const views = await Promise.all(all.slice(0, SHOWN).map((item) => getPersonalPortfolio(ctx, item.portfolio_id)));
  return (
    <Panel title="Portfolio" aria-label="Portfolio" actions={<More href="/portfolios">Open portfolios</More>}>
      {list.state !== "AVAILABLE" ? <Quiet>Portfolios could not be read just now.</Quiet> : all.length === 0 ? <Quiet>No portfolio is recorded yet.</Quiet> : (
        <ul className="ui m-0 list-none p-0 text-sm">
          {all.slice(0, SHOWN).map((item, index) => {
            const view = views[index];
            const total = view.state === "AVAILABLE" ? view.value.snapshot.total_value : null;
            return (
              <li key={item.portfolio_id} className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 truncate text-fg" translate="no">{item.name}</span>
                {total ? <span className="num shrink-0 text-fg">{formatPrice(total)} {item.base_currency}</span>
                  : <span className="shrink-0 text-fg-subtle">{view.state === "AVAILABLE" ? "Prices are missing" : "Could not be read"}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

async function Research({ ctx }: { ctx: WorkspaceContext }) {
  const [search, workspace] = await Promise.all([getAutoSearch(ctx), getCampaignWorkspace(ctx)]);
  const run = search.state === "AVAILABLE" ? search.value.run : null;
  const open = workspace.state === "AVAILABLE" ? workspace.value.campaigns.filter((item) => OPEN_CAMPAIGNS.includes(item.state)) : [];
  return (
    <Panel title="Research at work" aria-label="Research at work" actions={<More href="/strategy-lab/automatic">Open the search</More>}>
      <div className="ui grid gap-1 text-sm">
        {search.state !== "AVAILABLE" ? <Quiet>The automatic search could not be read just now.</Quiet>
          : !search.value.connected ? <Quiet>The automatic search does not run on this server.</Quiet>
            : <p className="m-0 text-fg"><span>Automatic search:</span> <strong>{run ? runWords(run)[0] : "Not reported"}</strong></p>}
        {workspace.state !== "AVAILABLE" ? <Quiet>Campaigns could not be read just now.</Quiet>
          : open.length === 0 ? <Quiet>No campaign is running or stopped halfway.</Quiet>
            : (
              <ul className="m-0 list-none p-0">
                {open.slice(0, SHOWN).map((item) => (
                  <li key={item.campaign_hash} className="flex items-baseline justify-between gap-3">
                    <Link href={`/strategy-lab/campaigns/${item.campaign_hash}`} translate="no" className="min-w-0 truncate text-accent-fg">{item.name}</Link>
                    <span className="shrink-0 text-fg-muted">{STATE_NAMES[item.state]}</span>
                  </li>
                ))}
              </ul>
            )}
        {open.length > SHOWN ? <More href="/strategy-lab/campaigns">All campaigns</More> : null}
      </div>
    </Panel>
  );
}

async function Decisions({ ctx }: { ctx: WorkspaceContext }) {
  const [ideas, theses] = await Promise.all([getIdeaLog(ctx, 0), getInvestmentThesisDiscovery(ctx)]);
  const overdue = ideas.state === "AVAILABLE" ? ideas.value.overdue : 0;
  const unreviewed = theses.state === "AVAILABLE" ? theses.value.items.filter((item) => item.review_state === null && !item.synthetic_demo).length : 0;
  const read = ideas.state === "AVAILABLE" && theses.state === "AVAILABLE";
  return (
    <Panel title="Waiting for your decision" aria-label="Waiting for your decision">
      <ul className="ui m-0 list-none p-0 text-sm">
        {overdue ? <li><Link href="/investments/ideas" className="text-accent-fg">{`Ideas past their last day without an outcome: ${overdue}`}</Link></li> : null}
        {unreviewed ? <li><Link href="/investments" className="text-accent-fg">{`Newest theses without a review: ${unreviewed}`}</Link></li> : null}
      </ul>
      {ideas.state !== "AVAILABLE" ? <Quiet>Ideas could not be read just now.</Quiet> : null}
      {theses.state !== "AVAILABLE" ? <Quiet>Theses could not be read just now.</Quiet> : null}
      {read && !overdue && !unreviewed ? <Quiet>No overdue idea and no unreviewed thesis among the newest.</Quiet> : null}
    </Panel>
  );
}

export function Overview({ ctx }: { ctx: WorkspaceContext }) {
  return (
    <div className="mb-5 grid gap-5 md:grid-cols-2" data-testid="overview">
      <Pilot ctx={ctx} />
      <Portfolio ctx={ctx} />
      <Research ctx={ctx} />
      <Decisions ctx={ctx} />
    </div>
  );
}
