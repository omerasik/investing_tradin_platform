"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { locate } from "../../lib/navigation";
import { cn } from "../../lib/cn";

/** The pages of the current area, as links (no buttons: pages keep <main> free of controls). */
export function AreaTabs() {
  const location = locate(usePathname());
  if (!location || location.area.pages.length < 2) return null;
  const { area, page: current } = location;
  return (
    <nav aria-label={`${area.label} pages`} className="border-b border-line-subtle bg-surface">
      <ul className="scroll-thin m-0 flex list-none items-stretch gap-0.5 overflow-x-auto px-2 lg:px-4">
        {area.pages.map((page) => {
          const active = page.href === current.href;
          return (
            <li key={page.href} className="shrink-0">
              <Link
                href={page.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex h-10 items-center px-3 text-sm no-underline",
                  active ? "font-semibold text-fg" : "text-fg-muted hover:text-fg",
                )}
              >
                {page.label}
                {active ? <span aria-hidden="true" className="absolute inset-x-3 bottom-0 h-0.5 bg-accent" /> : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
