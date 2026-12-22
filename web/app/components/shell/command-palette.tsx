"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Building2, ChartCandlestick, CornerDownLeft, Search, SunMoon } from "lucide-react";
import { allPages, pageMatches } from "../../lib/navigation";
import { EVIDENCE_CLASS_LABEL, EVIDENCE_CLASS_SHORT, type EvidenceClass } from "../../lib/evidence-class";
import { loadPaletteSeries, type PaletteSeries } from "../../lib/palette-series";
import { useInstrumentSearch } from "../../lib/instrument-search";
import { TONE_CLASS } from "../ui/badge";
import { Kbd } from "../ui/panel";
import { cn } from "../../lib/cn";
import { AREA_ICONS } from "./area-icon";
import { applyTheme } from "./theme-menu";

export const OPEN_PALETTE_EVENT = "tip:open-palette";

type Item =
  | { kind: "page"; id: string; href: string; title: string; detail: string; icon: React.ReactNode }
  | { kind: "instrument"; id: string; href: string; title: string; detail: string; synthetic: boolean }
  | { kind: "series"; id: string; href: string; title: string; detail: string; evidence: EvidenceClass }
  | { kind: "action"; id: string; title: string; detail: string; run: () => void };

const EVIDENCE_TONE: Record<EvidenceClass, keyof typeof TONE_CLASS> = {
  REAL: "positive", SYNTHETIC: "warning", RECOVERED: "blocked", CONFLICT: "negative", UNVERIFIED: "neutral",
};

/** Ctrl/Cmd+K or "/": jump to any page, instrument or recorded market series. A native modal dialog, keyboard first. */
export function CommandPalette({ fixtureFlag }: { fixtureFlag: boolean }) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [series, setSeries] = useState<PaletteSeries | "UNAVAILABLE" | null>(null);
  const [loading, setLoading] = useState(false);
  const request = useRef(0);
  const instruments = useInstrumentSearch(query);

  // The catalogue is read again on every open (never on a timer), so a reopened palette is not
  // stale; the previous list stays visible until the new read answers.
  const open = useCallback(() => {
    if (!dialog.current || dialog.current.open) return;
    setQuery("");
    setActive(0);
    dialog.current.showModal();
    input.current?.focus();
    const id = ++request.current;
    setLoading(true);
    loadPaletteSeries(fixtureFlag).then((result) => {
      if (id !== request.current) return;
      setSeries(result);
      setLoading(false);
    });
  }, [fixtureFlag]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (dialog.current?.open) dialog.current.close(); else open();
      } else if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey
        && !(event.target instanceof HTMLElement && event.target.closest("input, textarea, select, [contenteditable]"))) {
        event.preventDefault();
        open();
      }
    }
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_PALETTE_EVENT, open);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener(OPEN_PALETTE_EVENT, open); };
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const pages: Item[] = allPages().filter((page) => pageMatches(page, query)).map((page) => {
      const Icon = AREA_ICONS[page.area.id];
      return {
        kind: "page", id: `page:${page.href}`, href: page.href, title: page.label,
        detail: page.area.label === page.label ? page.description : `${page.area.label} · ${page.description}`, icon: <Icon aria-hidden="true" className="size-4" />,
      };
    });
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const seriesItems: Item[] = series && series !== "UNAVAILABLE"
      ? series.entries.filter((entry) => words.every((word) => `${entry.title} ${entry.detail} ${EVIDENCE_CLASS_LABEL[entry.evidence]} chart`.toLowerCase().includes(word)))
        .map((entry) => ({ kind: "series", id: `series:${entry.href}`, ...entry }))
      : [];
    const instrumentItems: Item[] = instruments.items.map((item) => ({ kind: "instrument", ...item }));
    const actions: Item[] = (["light", "dark", "system"] as const).map((theme) => ({
      kind: "action" as const, id: `action:theme:${theme}`, title: `Use ${theme} theme`,
      detail: theme === "system" ? "Follow this device" : "Appearance", run: () => applyTheme(theme),
    })).filter((action) => words.length > 0 && words.every((word) => `${action.title} appearance mode`.toLowerCase().includes(word)));
    // With a query, what was asked for by name comes before the pages that merely mention it.
    return words.length ? [...instrumentItems, ...pages, ...seriesItems, ...actions] : [...pages, ...seriesItems];
  }, [query, series, instruments.items]);

  const current = Math.min(active, Math.max(items.length - 1, 0));

  function choose(item: Item | undefined) {
    if (!item) return;
    dialog.current?.close();
    if (item.kind === "action") item.run();
    else router.push(item.href);
  }

  function onKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") { event.preventDefault(); setActive((current + 1) % Math.max(items.length, 1)); }
    else if (event.key === "ArrowUp") { event.preventDefault(); setActive((current - 1 + items.length) % Math.max(items.length, 1)); }
    else if (event.key === "Home") { event.preventDefault(); setActive(0); }
    else if (event.key === "End") { event.preventDefault(); setActive(Math.max(items.length - 1, 0)); }
    else if (event.key === "Enter") { event.preventDefault(); choose(items[current]); }
  }

  useEffect(() => {
    document.getElementById(`${listId}-${current}`)?.scrollIntoView({ block: "nearest" });
  }, [current, listId]);

  const groups: Array<[string, Item["kind"]]> = query.trim()
    ? [["Instruments", "instrument"], ["Pages", "page"], ["Recorded market series", "series"], ["Actions", "action"]]
    : [["Pages", "page"], ["Recorded market series", "series"]];
  let index = -1;

  return (
    <dialog
      ref={dialog}
      aria-label="Command palette"
      className="palette mx-auto mt-[12vh] w-[640px] max-w-[calc(100vw-24px)] overflow-hidden rounded-xl border-0 bg-surface p-0 text-fg shadow-pop"
      onClick={(event) => { if (event.target === dialog.current) dialog.current?.close(); }}
    >
      <div className="flex items-center gap-2.5 border-b border-line px-3.5">
        <Search aria-hidden="true" className="size-4 shrink-0 text-fg-subtle" />
        <input
          ref={input}
          value={query}
          onChange={(event) => { setQuery(event.target.value); setActive(0); }}
          onKeyDown={onKeyDown}
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-activedescendant={items.length ? `${listId}-${current}` : undefined}
          aria-autocomplete="list"
          aria-label="Search pages, instruments and market series"
          placeholder="Search instruments and pages"
          className="ui h-12 min-w-0 flex-1 border-0 bg-transparent text-base text-fg outline-none placeholder:text-fg-subtle focus-visible:outline-none"
          autoComplete="off"
          spellCheck={false}
        />
        <Kbd>Esc</Kbd>
      </div>
      <div id={listId} role="listbox" aria-label="Results" className="scroll-thin max-h-[min(60vh,440px)] overflow-y-auto p-1.5">
        {groups.map(([heading, kind]) => {
          const groupItems = items.filter((item) => item.kind === kind);
          const loadingNote = kind === "instrument"
            ? (instruments.state === "UNAVAILABLE" ? "Instrument search is unavailable right now." : null)
            : kind !== "series" ? null
            : series === null ? (loading ? "Loading catalogued series…" : null)
            : series === "UNAVAILABLE" ? (loading ? "Loading catalogued series…" : "Market series are unavailable right now.")
            : loading ? "Refreshing catalogued series…" : null;
          if (!groupItems.length && !loadingNote) return null;
          return (
            <div key={kind} role="group" aria-label={heading} className="mb-1">
              <div className="px-2.5 pb-1 pt-2 text-xs text-fg-subtle">{heading}</div>
              {loadingNote ? <div className="px-2.5 py-1.5 text-xs text-fg-subtle">{loadingNote}</div> : null}
              {groupItems.map((item) => {
                index += 1;
                const selected = index === current;
                const position = index;
                return (
                  <div
                    key={item.id}
                    id={`${listId}-${position}`}
                    role="option"
                    aria-selected={selected}
                    onMouseMove={() => setActive(position)}
                    onClick={() => choose(item)}
                    className={cn(
                      "flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-1.5",
                      selected ? "bg-surface-3 text-fg" : "text-fg-muted",
                    )}
                  >
                    <span className="flex size-5 shrink-0 items-center justify-center text-fg-subtle">
                      {item.kind === "page" ? item.icon
                        : item.kind === "instrument" ? <Building2 aria-hidden="true" className="size-4" />
                        : item.kind === "series" ? <ChartCandlestick aria-hidden="true" className="size-4" />
                        : <SunMoon aria-hidden="true" className="size-4" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium text-fg">{item.title}</span>
                      <span className="block truncate text-xs text-fg-subtle">{item.detail}</span>
                    </span>
                    {item.kind === "series" ? (
                      <span className={cn("shrink-0 rounded-sm px-1.5 py-0.5 text-xs font-medium", TONE_CLASS[EVIDENCE_TONE[item.evidence]])} title={EVIDENCE_CLASS_LABEL[item.evidence]}>
                        {EVIDENCE_CLASS_SHORT[item.evidence]}
                      </span>
                    ) : null}
                    {item.kind === "instrument" && item.synthetic ? <span className={cn("shrink-0 rounded-sm px-1.5 py-0.5 text-xs font-medium", TONE_CLASS.warning)}>Synthetic</span> : null}
                    {selected ? <CornerDownLeft aria-hidden="true" className="size-3.5 shrink-0 text-fg-subtle" /> : <span aria-hidden="true" className="size-3.5 shrink-0" />}
                  </div>
                );
              })}
            </div>
          );
        })}
        {items.length === 0 && !loading && instruments.state !== "LOADING" ? (
          <div className="px-3 py-6 text-center text-sm text-fg-subtle" role="status">Nothing matches “{query}”. Try a ticker, a company or a page name.</div>
        ) : null}
      </div>
      {series && series !== "UNAVAILABLE" && !series.lineageComplete ? (
        <p role="status" className="ui m-0 border-t border-line-subtle bg-warning-soft px-3.5 py-2 text-2xs text-warning-fg">
          The sealed-dataset list could not be read in full, so some series show &ldquo;provenance unverified&rdquo;.{" "}
          <a href="/markets" className="ui font-semibold text-warning-fg underline" onClick={() => dialog.current?.close()}>
            Open data sources for the full catalogue
          </a>
        </p>
      ) : null}
      <div className="flex items-center gap-3 border-t border-line-subtle px-3.5 py-2 text-2xs text-fg-subtle">
        <span className="flex items-center gap-1"><Kbd>↑</Kbd><Kbd>↓</Kbd> move</span>
        <span className="flex items-center gap-1"><Kbd>Enter</Kbd> open</span>
        <span className="flex items-center gap-1"><Kbd>/</Kbd> search from any page</span>
      </div>
    </dialog>
  );
}
