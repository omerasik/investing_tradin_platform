import { cookies } from "next/headers";
import type { EnvironmentInfo } from "../dashboard-config";
import { SIDEBAR_COOKIE, THEME_COOKIE, parseRail, parseTheme } from "../lib/preferences";
import { Sidebar } from "./shell/sidebar";
import { TopBar } from "./shell/top-bar";
import { WorkspaceTabs } from "./shell/workspace-tabs";
import { CommandPalette } from "./shell/command-palette";

/**
 * UX-1 application shell: workspace sidebar (desktop) or drawer (mobile), top bar with breadcrumb,
 * search, environment and safety status, the current workspace's page tabs, then the page.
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
        <WorkspaceTabs />
        {context}
        <main id="main-content" className="ui mx-auto w-full max-w-[1760px] flex-1 px-4 pb-10 pt-5 lg:px-6">
          {children}
          <footer className="ui mt-10 border-t border-line-subtle pt-3 text-2xs text-fg-subtle">
            Live trading is deliberately unavailable. This console has no live-execution,
            risk-override, kill-switch-bypass, or automatic strategy-activation control.
          </footer>
        </main>
      </div>
      <CommandPalette fixtureFlag={syntheticFixture} />
    </div>
  );
}
