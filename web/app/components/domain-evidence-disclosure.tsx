"use client";

import React, { useEffect, useRef } from "react";
import { ChevronDown } from "lucide-react";

/**
 * UX-2: the Command Center's domain evidence panels, collapsed by default under one disclosure.
 * Nothing inside is removed or changed. Deep links keep working: a URL fragment or a section
 * link that names an element inside opens the disclosure and scrolls that element into view.
 * Native ``<details>``, no injected styles: compatible with the strict nonce CSP.
 */
export function DomainEvidenceDisclosure({ sections, count, children }:
  { sections: readonly (readonly [string, string])[]; count: number; children: React.ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    const reveal = () => {
      const details = ref.current;
      const id = decodeURIComponent(window.location.hash.slice(1));
      if (!details || !id) return;
      const target = document.getElementById(id);
      if (!target || !details.contains(target)) return;
      if (!details.open) details.open = true;
      target.scrollIntoView({ block: "start" });
    };
    reveal();
    window.addEventListener("hashchange", reveal);
    return () => window.removeEventListener("hashchange", reveal);
  }, []);

  const open = () => { if (ref.current && !ref.current.open) ref.current.open = true; };

  return (
    <section className="ui mb-6" aria-labelledby="domain-evidence-heading">
      <div className="ui mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
        <h2 id="domain-evidence-heading" className="ui m-0 text-sm font-semibold text-fg">Domain evidence</h2>
        <nav aria-label="Domain evidence sections" className="ui">
          <ul className="ui m-0 flex list-none flex-wrap gap-x-3 gap-y-1 p-0 text-2xs">
            {sections.map(([id, label]) => (
              <li key={id}><a href={`#${id}`} onClick={open} className="ui text-fg-subtle hover:text-fg hover:underline">{label}</a></li>
            ))}
          </ul>
        </nav>
      </div>
      <details ref={ref} id="domain-evidence" className="disclosure ui rounded-lg border border-line bg-surface" data-domain-evidence>
        <summary className="ui flex items-center gap-2 px-4 py-2.5 text-xs font-medium text-fg-muted hover:text-fg">
          <ChevronDown aria-hidden="true" className="chev size-4" />
          <span>Show all {count} domain evidence sections</span>
          <span className="hidden text-fg-subtle sm:inline">Technical evidence behind each workspace, read-only</span>
        </summary>
        <div className="border-t border-line-subtle p-3">{children}</div>
      </details>
    </section>
  );
}
