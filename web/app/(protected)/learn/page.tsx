import Link from "next/link";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { Kbd } from "../../components/ui/panel";
import { TONE_CLASS } from "../../components/ui/badge";
import type { Tone } from "../../lib/status-language";
import { GLOSSARY, GLOSSARY_GROUPS } from "../../lib/glossary";
import { PRODUCT_NAME } from "../../lib/brand";
import { cn } from "../../lib/cn";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Learn");

const HOW_TO: readonly { title: string; body: string; href: string; action: string }[] = [
  { title: "Find a company", body: "Set filters such as revenue growth or debt, then star what looks interesting to keep it in your watchlist.", href: "/instruments/screener", action: "Open the screener" },
  { title: "Read its results", body: "Open a company to see its reported figures. Every number links to the filing it came from, and missing figures are marked as missing.", href: "/instruments", action: "Browse instruments" },
  { title: "Look at the price", body: "Charts show recorded history only. Gaps in the data are drawn as gaps, and the header says how old the newest bar is.", href: "/chart", action: "Open charts" },
  { title: "Write down your case", body: "A thesis states why you would own something and what would prove you wrong. Decide that before you look at the result.", href: "/investments", action: "See theses" },
  { title: "Track what you own", body: "Enter your purchases and a current price for each holding to see profit or loss, allocation and concentration.", href: "/portfolios", action: "Open portfolios" },
  { title: "Test a trading idea", body: "A study tries many settings on past data. Read the robustness checks before the return: they show whether the result could be luck.", href: "/strategy-lab", action: "Open the strategy lab" },
  { title: "Practise first", body: "Paper trading runs the same order steps as real trading against recorded prices, with no money and no broker.", href: "/paper", action: "Open paper trading" },
];

const LABELS: readonly { label: string; tone: Tone; meaning: string }[] = [
  { label: "Verified", tone: "positive", meaning: "Real recorded data whose source and fingerprint were checked." },
  { label: "Reconstructed", tone: "blocked", meaning: "Real data rebuilt from other records because the original was incomplete. The page says how." },
  { label: "Estimated", tone: "accent", meaning: "Calculated by a model or formula from other values, not observed. The method is named beside it." },
  { label: "Simulated", tone: "accent", meaning: "The outcome of a backtest or paper trade. It did not happen in a real market." },
  { label: "Manual", tone: "neutral", meaning: "Typed in by you, such as a portfolio price. It is as accurate as what you entered." },
  { label: "Synthetic", tone: "warning", meaning: "Generated to test the platform. It says nothing about any market." },
  { label: "Stale", tone: "warning", meaning: "It was correct once, but is older than it should be. Do not act on it as current." },
  { label: "Conflicting", tone: "negative", meaning: "Sources disagree and the platform will not pick one for you." },
  { label: "Unverified", tone: "neutral", meaning: "Recorded, but its origin has not been confirmed." },
  { label: "Unavailable", tone: "neutral", meaning: "There is no trustworthy value. It is left empty instead of guessed, and is never shown as zero." },
];

function Heading({ id, children }: { id: string; children: string }) {
  return <h2 id={id} className="ui m-0 mb-3 scroll-mt-20 text-lg font-semibold text-fg">{children}</h2>;
}

/** Everything a newcomer needs, on one page of plain text. */
export default function LearnPage() {
  return (
    <div className="ui max-w-[920px]">
      <WorkspaceToolbar title="Learn" subtitle="What this is for, how to use it and what the words mean." />

      <nav aria-label="On this page" className="mb-8 flex flex-wrap gap-x-5 gap-y-1 border-b border-line pb-3 text-sm">
        {[["#about", "What it does"], ["#how-to", "How to"], ["#labels", "Data labels"], ["#glossary", "Glossary"], ["#shortcuts", "Shortcuts"]].map(([href, label]) => (
          <a key={href} href={href} className="ui text-accent-fg hover:underline">{label}</a>
        ))}
      </nav>

      <section aria-labelledby="about" className="mb-10 max-w-[70ch] text-base text-fg">
        <Heading id="about">What it does</Heading>
        <p className="ui m-0 mb-3">{PRODUCT_NAME} helps you decide what to invest in and whether a trading idea holds up. It keeps the evidence behind every number, and tells you when there is none.</p>
        <p className="ui m-0">It is not a broker. It cannot place a real order, move money or tell you what to buy, and it shows recorded data, not live prices.</p>
      </section>

      <section aria-labelledby="how-to" className="mb-10">
        <Heading id="how-to">How to</Heading>
        <dl className="ui m-0 divide-y divide-line-subtle border-y border-line-subtle">
          {HOW_TO.map((item) => (
            <div key={item.title} className="grid gap-x-6 gap-y-1 py-3.5 sm:grid-cols-[180px_minmax(0,1fr)_auto]">
              <dt className="ui text-base font-medium text-fg">{item.title}</dt>
              <dd className="ui m-0 max-w-[62ch] text-base text-fg-muted">{item.body}</dd>
              <dd className="ui m-0 text-sm sm:text-right"><Link href={item.href} className="ui whitespace-nowrap text-accent-fg hover:underline">{item.action}</Link></dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="labels" className="mb-10">
        <Heading id="labels">Data labels</Heading>
        <p className="ui m-0 mb-3 max-w-[70ch] text-base text-fg-muted">A label tells you how far to trust a value.</p>
        <dl className="ui m-0 divide-y divide-line-subtle border-y border-line-subtle">
          {LABELS.map((item) => (
            <div key={item.label} className="grid items-baseline gap-x-6 gap-y-1 py-2.5 sm:grid-cols-[180px_minmax(0,1fr)]">
              <dt className="ui"><span className={cn("rounded-sm px-1.5 py-0.5 text-xs font-medium", TONE_CLASS[item.tone])}>{item.label}</span></dt>
              <dd className="ui m-0 max-w-[70ch] text-base text-fg-muted">{item.meaning}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="glossary" className="mb-10">
        <Heading id="glossary">Glossary</Heading>
        {GLOSSARY_GROUPS.map((group) => (
          <div key={group} className="mb-6">
            <h3 className="ui m-0 mb-1 text-base font-medium text-fg-muted">{group}</h3>
            <dl className="ui m-0 divide-y divide-line-subtle border-y border-line-subtle">
              {GLOSSARY.filter((entry) => entry.group === group).map((entry) => (
                <div key={entry.id} id={entry.id} className="grid scroll-mt-20 gap-x-6 gap-y-0.5 py-2.5 target:bg-accent-soft sm:grid-cols-[180px_minmax(0,1fr)]">
                  <dt className="ui text-base font-medium text-fg">{entry.term}</dt>
                  <dd className="ui m-0 max-w-[70ch] text-base text-fg-muted">{entry.definition}</dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </section>

      <section aria-labelledby="shortcuts" className="mb-6">
        <Heading id="shortcuts">Shortcuts</Heading>
        <dl className="ui m-0 grid max-w-[420px] grid-cols-[auto_1fr] items-center gap-x-6 gap-y-2 text-base text-fg-muted">
          <dt className="ui flex gap-1"><Kbd>/</Kbd></dt><dd className="ui m-0">Search from any page</dd>
          <dt className="ui flex gap-1"><Kbd>Ctrl</Kbd><Kbd>K</Kbd></dt><dd className="ui m-0">Open or close search</dd>
          <dt className="ui flex gap-1"><Kbd>↑</Kbd><Kbd>↓</Kbd></dt><dd className="ui m-0">Move through results</dd>
          <dt className="ui flex gap-1"><Kbd>Enter</Kbd></dt><dd className="ui m-0">Open the selected result</dd>
          <dt className="ui flex gap-1"><Kbd>Esc</Kbd></dt><dd className="ui m-0">Close</dd>
        </dl>
      </section>
    </div>
  );
}
