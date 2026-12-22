import { cookies } from "next/headers";
import type { EnvironmentInfo } from "../dashboard-config";
import { SIDEBAR_COOKIE, THEME_COOKIE, parseRail, parseTheme } from "../lib/preferences";
import { Sidebar } from "./shell/sidebar";
import { TopBar } from "./shell/top-bar";
import { AreaTabs } from "./shell/area-tabs";
import { CommandPalette } from "./shell/command-palette";

/**
 * Application shell: sidebar (desktop) or drawer (mobile), top bar with breadcrumb, search,
 * environment and safety status, the current area's page tabs, the data notice, then the page.
 */
export async function AppShell({
  children,
  environment,
  context,
  syntheticFixture = false,
}: {
  children: React.ReactNode;
  environment: EnvironmentInfo;
  /** The deployment's data-kind strip (EvidenceContext), rendered above every page. */
  context?: React.ReactNode;
  syntheticFixture?: boolean;
}) {
  const store = await cookies();
  const rail = parseRail(store.get(SIDEBAR_COOKIE)?.value);
  const theme = parseTheme(store.get(THEME_COOKIE)?.value);
  return (
    <div className="ui flex min-h-dvh">
      <Sidebar initialRail={rail} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar environment={environment} theme={theme} />
        <AreaTabs />
        {context}
        <main id="main-content" className="ui mx-auto w-full max-w-[1680px] flex-1 px-4 pb-12 pt-5 lg:px-6">
          {children}
        </main>
      </div>
      <CommandPalette fixtureFlag={syntheticFixture} />
    </div>
  );
}
