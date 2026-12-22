"use client";

import Link from "next/link";
import { useState } from "react";
import { ChevronRight, X } from "lucide-react";
import { INTRO_COOKIE, preferenceCookie } from "../../lib/preferences";
import { PRODUCT_NAME } from "../../lib/brand";
import { AREA_ICONS } from "../shell/area-icon";
import type { AreaId } from "../../lib/navigation";

const TASKS: readonly { area: AreaId; href: string; task: string; how: string }[] = [
  { area: "screener", href: "/instruments/screener", task: "Find companies worth a look", how: "Filter by growth, margins, debt and valuation" },
  { area: "instruments", href: "/instruments", task: "Study one company", how: "Reported results, each traced to its filing" },
  { area: "charts", href: "/chart", task: "Read a price chart", how: "Recorded history, with gaps shown as gaps" },
  { area: "portfolios", href: "/portfolios", task: "Track what you own", how: "Holdings, cost, profit or loss and concentration" },
  { area: "strategy-lab", href: "/strategy-lab", task: "Test a trading idea", how: "Search settings, then check the result is not luck" },
  { area: "paper", href: "/paper", task: "Practise without money", how: "Simulated orders against recorded prices" },
];

/** What the platform is for and where to begin; hidden for good once dismissed (Settings brings it back). */
export function Intro({ initiallyHidden }: { initiallyHidden: boolean }) {
  const [hidden, setHidden] = useState(initiallyHidden);
  if (hidden) return null;
  function hide() {
    document.cookie = preferenceCookie(INTRO_COOKIE, "hidden", location.protocol === "https:");
    setHidden(true);
  }
  return (
    <section aria-labelledby="intro-heading" className="ui mb-6 rounded-lg border border-line bg-surface">
      <div className="flex items-start justify-between gap-4 px-4 pt-3.5">
        <div className="max-w-[100ch]">
          <h2 id="intro-heading" className="ui m-0 text-base font-semibold text-fg">What would you like to do?</h2>
          <p className="ui m-0 mt-0.5 text-sm text-fg-muted">
            {PRODUCT_NAME} helps you research investments and test ideas against recorded data. It never places a real order.{" "}
            <Link href="/learn" className="text-accent-fg">How it works</Link>
          </p>
        </div>
        <button type="button" onClick={hide} aria-label="Hide this introduction" title="Hide this introduction"
          className="ui -mr-1.5 inline-flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent p-0 text-fg-subtle hover:bg-surface-2 hover:text-fg">
          <X aria-hidden="true" className="size-4" />
        </button>
      </div>
      <ul className="ui m-0 grid list-none gap-x-4 p-2 sm:grid-cols-2 xl:grid-cols-3">
        {TASKS.map(({ area, href, task, how }) => {
          const Icon = AREA_ICONS[area];
          return (
            <li key={href}>
              <Link href={href} className="ui group flex items-center gap-3 rounded-md px-2 py-2 hover:bg-surface-2">
                <Icon aria-hidden="true" className="size-[18px] shrink-0 text-accent-fg" />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-fg">{task}</span>
                  <span className="block truncate text-xs text-fg-subtle">{how}</span>
                </span>
                <ChevronRight aria-hidden="true" className="size-4 shrink-0 text-fg-subtle opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
