"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { ChevronRight, LogOut, Menu, Search, ShieldOff, X } from "lucide-react";
import type { EnvironmentInfo } from "../../dashboard-config";
import { locate } from "../../lib/navigation";
import type { Theme } from "../../lib/preferences";
import { Kbd } from "../ui/panel";
import { Brand, WorkspaceNav } from "./sidebar";
import { ThemeToggle } from "./theme-toggle";
import { EnvironmentBadge } from "./environment-badge";
import { OPEN_PALETTE_EVENT } from "./command-palette";

/** Below lg the workspaces live in a native modal drawer (focus trap, Escape and inert page for free). */
function MobileNav() {
  const dialog = useRef<HTMLDialogElement>(null);
  const pathname = usePathname();
  useEffect(() => { dialog.current?.close(); }, [pathname]);
  return (
    <>
      <button
        type="button"
        onClick={() => dialog.current?.showModal()}
        aria-label="Open navigation"
        className="ui inline-flex size-8 cursor-pointer items-center justify-center rounded-md border border-line bg-transparent p-0 text-fg-muted hover:text-fg lg:hidden"
      >
        <Menu aria-hidden="true" className="size-4" />
      </button>
      <dialog
        ref={dialog}
        aria-label="Navigation"
        className="drawer m-0 h-dvh max-h-none w-[280px] max-w-[85vw] border-0 border-r border-line bg-surface p-0 text-fg"
        onClick={(event) => { if (event.target === dialog.current) dialog.current?.close(); }}
      >
        <div className="flex h-12 items-center justify-between border-b border-line-subtle px-3.5">
          <Brand />
          <button
            type="button"
            onClick={() => dialog.current?.close()}
            aria-label="Close navigation"
            className="ui inline-flex size-8 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent p-0 text-fg-muted hover:bg-surface-2 hover:text-fg"
          >
            <X aria-hidden="true" className="size-4" />
          </button>
        </div>
        <div className="py-3"><WorkspaceNav onNavigate={() => dialog.current?.close()} /></div>
      </dialog>
    </>
  );
}

export function TopBar({ environment, theme }: { environment: EnvironmentInfo; theme: Theme }) {
  const pathname = usePathname();
  const location = locate(pathname);
  const pageLabel = location?.page.href === "/dashboard" ? "Command Center" : location?.page.label;
  return (
    <header
      aria-label="Application top bar"
      className="app-topbar sticky top-0 z-30 flex h-12 items-center gap-2 border-b border-line-subtle bg-bg/90 px-3 backdrop-blur-sm lg:px-6"
    >
      <MobileNav />
      <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
        <ol className="m-0 flex min-w-0 list-none items-center gap-1 p-0 text-xs">
          {location ? (
            <>
              <li className="hidden shrink-0 sm:block">
                <Link href={location.workspace.pages[0].href} className="text-fg-subtle no-underline hover:text-fg">
                  {location.workspace.label}
                </Link>
              </li>
              <li aria-hidden="true" className="hidden text-fg-subtle sm:block"><ChevronRight className="size-3.5" /></li>
              <li className="min-w-0 truncate font-semibold text-fg" aria-current="page">{pageLabel}</li>
            </>
          ) : (
            <li className="font-semibold text-fg">Trade Investing Panel</li>
          )}
        </ol>
      </nav>

      <button
        type="button"
        onClick={() => window.dispatchEvent(new Event(OPEN_PALETTE_EVENT))}
        aria-label="Search pages and market series"
        aria-keyshortcuts="Control+K Meta+K"
        className="ui hidden h-8 w-64 cursor-pointer items-center gap-2 rounded-md border border-line bg-surface px-2.5 text-xs text-fg-subtle hover:border-line-strong hover:text-fg-muted md:flex"
      >
        <Search aria-hidden="true" className="size-3.5" />
        <span className="flex-1 text-left">Search or jump to…</span>
        <Kbd>Ctrl K</Kbd>
      </button>
      <button
        type="button"
        onClick={() => window.dispatchEvent(new Event(OPEN_PALETTE_EVENT))}
        aria-label="Search pages and market series"
        className="ui inline-flex size-8 cursor-pointer items-center justify-center rounded-md border border-line bg-transparent p-0 text-fg-muted md:hidden"
      >
        <Search aria-hidden="true" className="size-4" />
      </button>

      <div className="flex shrink-0 items-center gap-1.5">
        <EnvironmentBadge info={environment} />
        <span
          className="inline-flex h-7 items-center gap-1.5 rounded-md border border-positive/30 bg-positive-soft px-2 text-2xs font-semibold text-positive-fg"
          title="Research and paper trading only. No broker, no order routing, no real funds."
        >
          <ShieldOff aria-hidden="true" className="size-3.5" />
          <span className="hidden xl:inline">LIVE TRADING: DISABLED</span>
          <span className="sr-only xl:hidden">Live trading disabled</span>
        </span>
        <ThemeToggle initial={theme} />
        <form action="/api/auth/logout" method="POST" className="m-0">
          <button
            type="submit"
            className="ui inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-transparent bg-transparent px-2 text-xs font-medium text-fg-subtle hover:bg-surface-2 hover:text-fg"
          >
            <LogOut aria-hidden="true" className="size-4" />
            <span className="hidden sm:inline">Sign out</span>
            <span className="sr-only sm:hidden">Sign out</span>
          </button>
        </form>
      </div>
    </header>
  );
}
