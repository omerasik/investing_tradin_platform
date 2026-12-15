"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { PanelLeftClose, PanelLeftOpen, ShieldCheck } from "lucide-react";
import { WORKSPACES, locate } from "../../lib/navigation";
import { SIDEBAR_COOKIE, preferenceCookie } from "../../lib/preferences";
import { cn } from "../../lib/cn";
import { BrandMark } from "./brand-mark";
import { WORKSPACE_ICONS } from "./workspace-icon";

/**
 * The eight workspaces. A workspace link opens its first page; the pages of the current
 * workspace are its tabs (WorkspaceTabs), so no destination is listed twice.
 */
export function WorkspaceNav({ rail = false, onNavigate }: { rail?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const current = locate(pathname)?.workspace.id;
  return (
    <nav aria-label="Workspaces" className="flex flex-col gap-0.5 px-2">
      <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
        {WORKSPACES.map((workspace) => {
          const Icon = WORKSPACE_ICONS[workspace.id];
          const active = workspace.id === current;
          const href = workspace.pages[0].href;
          return (
            <li key={workspace.id}>
              <Link
                href={href}
                onClick={onNavigate}
                aria-current={active ? (pathname === href ? "page" : "true") : undefined}
                title={rail ? `${workspace.label}: ${workspace.summary}` : workspace.summary}
                data-workspace={workspace.id}
                className={cn(
                  "group relative flex h-9 items-center gap-3 rounded-md px-2.5 text-sm font-medium no-underline transition-colors",
                  active ? "bg-accent-soft text-fg" : "text-fg-muted hover:bg-surface-2 hover:text-fg",
                  rail && "justify-center px-0",
                )}
              >
                {active ? <span aria-hidden="true" className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-accent" /> : null}
                <Icon aria-hidden="true" className={cn("size-[18px] shrink-0", active ? "text-accent-fg" : "text-fg-subtle group-hover:text-fg-muted")} />
                <span className={cn("truncate", rail && "sr-only")}>{workspace.label}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

export function Brand({ rail = false }: { rail?: boolean }) {
  return (
    <Link href="/dashboard" className={cn("flex min-w-0 items-center gap-2.5 no-underline", rail && "justify-center")}>
      <BrandMark className="size-7 shrink-0" />
      <span className={cn("min-w-0 leading-tight", rail && "sr-only")}>
        <span className="block truncate text-sm font-semibold text-fg">Trade Investing Panel</span>
        <span className="block truncate text-2xs text-fg-subtle">Research workstation</span>
      </span>
    </Link>
  );
}

/** Desktop sidebar: full width or an icon rail, remembered in a display cookie. Hidden below lg. */
export function Sidebar({ initialRail }: { initialRail: boolean }) {
  const [rail, setRail] = useState(initialRail);
  function toggle() {
    const next = !rail;
    setRail(next);
    document.cookie = preferenceCookie(SIDEBAR_COOKIE, next ? "rail" : "full", location.protocol === "https:");
  }
  return (
    <aside
      aria-label="Sidebar"
      data-rail={rail ? "true" : "false"}
      className={cn(
        "app-sidebar sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line-subtle bg-surface lg:flex",
        rail ? "w-[60px]" : "w-[228px]",
      )}
    >
      <div className={cn("flex h-12 items-center border-b border-line-subtle", rail ? "justify-center px-2" : "px-3.5")}>
        <Brand rail={rail} />
      </div>
      <div className="scroll-thin flex-1 overflow-y-auto py-3">
        <WorkspaceNav rail={rail} />
      </div>
      <div className={cn("flex flex-col gap-2 border-t border-line-subtle p-2", rail && "items-center")}>
        <div
          className={cn("flex items-center gap-2 rounded-md px-2 py-1.5 text-2xs text-fg-subtle", rail && "justify-center px-0")}
          title="Research and paper trading only. Live trading, brokers and order routing are not available."
        >
          <ShieldCheck aria-hidden="true" className="size-4 shrink-0 text-positive-fg" />
          <span className={cn(rail && "sr-only")}>Research &amp; paper only</span>
        </div>
        <button
          type="button"
          onClick={toggle}
          aria-expanded={!rail}
          aria-label={rail ? "Expand sidebar" : "Collapse sidebar"}
          title={rail ? "Expand sidebar" : "Collapse sidebar"}
          className={cn(
            "ui flex h-8 cursor-pointer items-center gap-2 rounded-md border-0 bg-transparent px-2 text-xs font-medium text-fg-subtle hover:bg-surface-2 hover:text-fg",
            rail && "justify-center",
          )}
        >
          {rail ? <PanelLeftOpen aria-hidden="true" className="size-4" /> : <PanelLeftClose aria-hidden="true" className="size-4" />}
          <span className={cn(rail && "sr-only")}>Collapse</span>
        </button>
      </div>
    </aside>
  );
}
