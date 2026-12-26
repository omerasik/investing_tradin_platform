"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { LockKeyhole, LogOut, Menu, Search, X } from "lucide-react";
import type { EnvironmentInfo } from "../../dashboard-config";
import { PRODUCT_NAME } from "../../lib/brand";
import { locate } from "../../lib/navigation";
import type { Theme } from "../../lib/preferences";
import { Kbd } from "../ui/panel";
import { Brand, MainNav } from "./sidebar";
import { ThemeButton } from "./theme-menu";
import { LanguageButton } from "./language-button";
import { EnvironmentBadge } from "./environment-badge";
import { OPEN_PALETTE_EVENT } from "./command-palette";

const ICON_BUTTON = "ui inline-flex size-8 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent p-0 text-fg-muted hover:bg-surface-2 hover:text-fg";

/** Below lg the navigation lives in a native modal drawer (focus trap, Escape and inert page for free). */
function MobileNav() {
  const dialog = useRef<HTMLDialogElement>(null);
  const pathname = usePathname();
  useEffect(() => { dialog.current?.close(); }, [pathname]);
  return (
    <>
      <button type="button" onClick={() => dialog.current?.showModal()} aria-label="Open navigation" className={`${ICON_BUTTON} lg:hidden`}>
        <Menu aria-hidden="true" className="size-[18px]" />
      </button>
      <dialog
        ref={dialog}
        aria-label="Navigation"
        className="drawer m-0 h-dvh max-h-none w-[280px] max-w-[85vw] border-0 border-r border-line bg-surface p-0 text-fg"
        onClick={(event) => { if (event.target === dialog.current) dialog.current?.close(); }}
      >
        <div className="flex h-12 items-center justify-between pl-4 pr-2">
          <Brand />
          <button type="button" onClick={() => dialog.current?.close()} aria-label="Close navigation" className={ICON_BUTTON}>
            <X aria-hidden="true" className="size-4" />
          </button>
        </div>
        <div className="h-[calc(100dvh-3rem)] overflow-y-auto pb-3"><MainNav onNavigate={() => dialog.current?.close()} /></div>
      </dialog>
    </>
  );
}

function Breadcrumb() {
  const location = locate(usePathname());
  if (!location) return <span className="text-sm font-medium text-fg">{PRODUCT_NAME}</span>;
  const { section, area, page } = location;
  // The parts the page is inside of, without repeating a name (a single-page area is its page).
  const parents = [
    section.label ? { key: "section", label: section.label } : null,
    area.pages.length > 1 && area.label !== page.label ? { key: "area", label: area.label, href: area.pages[0].href } : null,
  ].filter((part): part is { key: string; label: string; href?: string } => part !== null);
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="m-0 flex min-w-0 list-none items-center gap-1.5 p-0 text-sm">
        {parents.map((part) => (
          <li key={part.key} className="hidden shrink-0 items-center gap-1.5 text-fg-subtle sm:flex">
            {part.href ? <Link href={part.href} className="text-fg-subtle no-underline hover:text-fg">{part.label}</Link> : part.label}
            <span aria-hidden="true">/</span>
          </li>
        ))}
        <li className="min-w-0 truncate font-medium text-fg" aria-current="page">{page.label}</li>
      </ol>
    </nav>
  );
}

export function TopBar({ environment, theme }: { environment: EnvironmentInfo; theme: Theme }) {
  const openSearch = () => window.dispatchEvent(new Event(OPEN_PALETTE_EVENT));
  return (
    <header aria-label="Application top bar" className="sticky top-0 z-30 flex h-12 items-center gap-2 border-b border-line bg-surface px-2 lg:px-4">
      <MobileNav />
      <div className="min-w-0 flex-1"><Breadcrumb /></div>

      <button
        type="button"
        onClick={openSearch}
        aria-keyshortcuts="Control+K Meta+K"
        className="ui hidden h-8 w-[min(30vw,340px)] cursor-pointer items-center gap-2 rounded-md border border-line bg-surface-inset px-2.5 text-sm text-fg-subtle hover:border-line-strong hover:text-fg-muted md:flex"
      >
        <Search aria-hidden="true" className="size-4" />
        <span className="flex-1 text-left">Search instruments and pages</span>
        <span aria-hidden="true"><Kbd>Ctrl K</Kbd></span>
      </button>
      <button type="button" onClick={openSearch} aria-label="Search instruments and pages" className={`${ICON_BUTTON} md:hidden`}>
        <Search aria-hidden="true" className="size-[18px]" />
      </button>

      <div className="flex min-w-0 flex-1 shrink-0 items-center justify-end gap-1 sm:gap-2.5">
        <EnvironmentBadge info={environment} />
        <span
          className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-fg-muted"
          title="Research and paper trading only. There is no broker connection, no order routing and no real money."
        >
          <LockKeyhole aria-hidden="true" className="size-3.5 text-positive-fg" />
          <span className="hidden xl:inline">Live trading: disabled</span>
          <span className="sr-only xl:hidden">Live trading is disabled</span>
        </span>
        <LanguageButton />
        <ThemeButton initial={theme} />
        <form action="/api/auth/logout" method="POST" className="m-0">
          <button type="submit" aria-label="Sign out" title="Sign out" className={ICON_BUTTON}>
            <LogOut aria-hidden="true" className="size-4" />
          </button>
        </form>
      </div>
    </header>
  );
}
