"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { SECTIONS, locate, type NavSection } from "../../lib/navigation";
import { SIDEBAR_COOKIE, preferenceCookie } from "../../lib/preferences";
import { PRODUCT_NAME, PRODUCT_TAGLINE } from "../../lib/brand";
import { cn } from "../../lib/cn";
import { BrandMark } from "./brand-mark";
import { AREA_ICONS } from "./area-icon";

const MAIN = SECTIONS.filter((section) => section.id !== "help");
const HELP = SECTIONS.filter((section) => section.id === "help");

function Section({ section, rail, current, pathname, onNavigate }: {
  section: NavSection; rail: boolean; current: string | undefined; pathname: string; onNavigate?: () => void;
}) {
  const headingId = `nav-${section.id}`;
  return (
    <div>
      {section.label ? (
        <h2 id={headingId} className={cn("ui m-0 px-2.5 pb-1 pt-4 text-2xs font-medium text-fg-subtle", rail && "sr-only")}>{section.label}</h2>
      ) : null}
      {section.label && rail ? <div aria-hidden="true" className="mx-2 my-2 border-t border-line-subtle" /> : null}
      <ul aria-labelledby={section.label ? headingId : undefined} className="m-0 flex list-none flex-col gap-px p-0">
        {section.areas.map((area) => {
          const Icon = AREA_ICONS[area.id];
          const active = area.id === current;
          const href = area.pages[0].href;
          return (
            <li key={area.id}>
              <Link
                href={href}
                onClick={onNavigate}
                aria-current={active ? (pathname === href ? "page" : "true") : undefined}
                title={rail ? `${area.label}: ${area.summary}` : area.summary}
                data-area={area.id}
                className={cn(
                  "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-sm no-underline",
                  active ? "bg-surface-3 font-semibold text-fg" : "text-fg-muted hover:bg-surface-2 hover:text-fg",
                  rail && "justify-center px-0",
                )}
              >
                <Icon aria-hidden="true" className={cn("size-4 shrink-0", active ? "text-accent-fg" : "text-fg-subtle")} />
                <span className={cn("truncate", rail && "sr-only")}>{area.label}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** The sidebar entries. ``part`` splits the everyday areas from Learn and Settings in the footer. */
export function MainNav({ rail = false, onNavigate }: { rail?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const current = locate(pathname)?.area.id;
  return (
    <nav aria-label="Main" className="flex min-h-full flex-col px-2">
      <div>{MAIN.map((section) => <Section key={section.id} {...{ section, rail, current, pathname, onNavigate }} />)}</div>
      <div className="mt-auto pt-4">{HELP.map((section) => <Section key={section.id} {...{ section, rail, current, pathname, onNavigate }} />)}</div>
    </nav>
  );
}

export function Brand({ rail = false }: { rail?: boolean }) {
  return (
    <Link href="/dashboard" className={cn("flex min-w-0 items-center gap-2.5 no-underline", rail && "justify-center")}>
      <BrandMark className="size-6 shrink-0" />
      <span className={cn("min-w-0 leading-tight", rail && "sr-only")}>
        <span className="block truncate text-base font-semibold text-fg">{PRODUCT_NAME}</span>
        <span className="sr-only">{PRODUCT_TAGLINE}</span>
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
  const label = rail ? "Expand sidebar" : "Collapse sidebar";
  const toggleButton = (
    <button
      type="button"
      onClick={toggle}
      aria-expanded={!rail}
      aria-label={label}
      title={label}
      className="ui inline-flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent p-0 text-fg-subtle hover:bg-surface-2 hover:text-fg"
    >
      {rail ? <PanelLeftOpen aria-hidden="true" className="size-4" /> : <PanelLeftClose aria-hidden="true" className="size-4" />}
    </button>
  );
  return (
    <aside
      aria-label="Sidebar"
      data-rail={rail ? "true" : "false"}
      className={cn(
        "sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-surface lg:flex",
        rail ? "w-14" : "w-[212px]",
      )}
    >
      <div className={cn("flex h-12 shrink-0 items-center justify-between", rail ? "justify-center px-2" : "pl-4 pr-2")}>
        <Brand rail={rail} />
        {rail ? null : toggleButton}
      </div>
      <div className="scroll-thin flex-1 overflow-y-auto pb-2 pt-1"><MainNav rail={rail} /></div>
      {rail ? <div className="flex justify-center border-t border-line-subtle py-2">{toggleButton}</div> : null}
    </aside>
  );
}
