"use client";

import React, { useEffect, useRef } from "react";

/**
 * A disclosure that floats over the page. It is a native ``details`` element, so it opens without
 * script; a click outside or Escape closes it, and Escape returns the focus to its button.
 */
export function Popover({ summary, summaryClassName, panelClassName, children, ...rest }: {
  summary: React.ReactNode; summaryClassName?: string; panelClassName?: string; children: React.ReactNode;
} & React.HTMLAttributes<HTMLDetailsElement>) {
  const root = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (event: Event) => {
      const element = root.current;
      if (!element?.open) return;
      if (event instanceof KeyboardEvent) {
        if (event.key !== "Escape") return;
        if (element.contains(document.activeElement)) element.querySelector("summary")?.focus();
      } else if (element.contains(event.target as Node)) return;
      element.open = false;
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, []);
  return (
    <details ref={root} {...rest} className="disclosure">
      <summary className={summaryClassName}>{summary}</summary>
      <div className={panelClassName}>{children}</div>
    </details>
  );
}
