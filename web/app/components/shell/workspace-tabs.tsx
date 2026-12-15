"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { locate, routeMatches } from "../../lib/navigation";
import { cn } from "../../lib/cn";

/** The pages of the current workspace, as links (no buttons: pages keep <main> free of controls). */
export function WorkspaceTabs() {
  const pathname = usePathname();
  const location = locate(pathname);
  if (!location || location.workspace.pages.length < 2) return null;
  const { workspace } = location;
  return (
    <nav aria-label={`${workspace.label} pages`} className="border-b border-line-subtle bg-surface/60">
      <ul className="scroll-thin m-0 flex list-none items-stretch gap-1 overflow-x-auto px-4 lg:px-6">
        {workspace.pages.map((page) => {
          const active = routeMatches(pathname, page.href);
          return (
            <li key={page.href} className="shrink-0">
              <Link
                href={page.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex h-10 items-center px-2.5 text-xs font-medium no-underline transition-colors",
                  active ? "text-fg" : "text-fg-subtle hover:text-fg",
                )}
              >
                {page.label}
                {active ? <span aria-hidden="true" className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-accent" /> : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
