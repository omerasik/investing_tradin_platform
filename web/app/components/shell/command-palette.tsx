"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { ArrowRight, ChartCandlestick, CornerDownLeft, Moon, Search } from "lucide-react";
import { allPages, pageMatches } from "../../lib/navigation";
import { EVIDENCE_CLASS_LABEL, evidenceClass, type EvidenceClass } from "../../lib/evidence-class";
import { seriesIsSynthetic } from "../../lib/series-evidence";
import { TONE_CLASS } from "../ui/badge";
import { Kbd } from "../ui/panel";
import { cn } from "../../lib/cn";
import { WORKSPACE_ICONS } from "./workspace-icon";
import { applyTheme } from "./theme-toggle";

export const OPEN_PALETTE_EVENT = "tip:open-palette";

type SeriesEntry = { href: string; title: string; detail: string; evidence: EvidenceClass };
type Item =
  | { kind: "page"; id: string; href: string; title: string; detail: string; icon: React.ReactNode }
  | { kind: "series"; id: string; href: string; title: string; detail: string; evidence: EvidenceClass }
  | { kind: "action"; id: string; title: string; detail: string; run: () => void };

const EVIDENCE_TONE: Record<EvidenceClass, keyof typeof TONE_CLASS> = {
  REAL: "positive", SYNTHETIC: "warning", RECOVERED: "blocked", CONFLICT: "negative", UNVERIFIED: "neutral",
};

type CatalogItem = { manifest_hash: string; label: string; dataset_version_id: string; instrument: string | null; tier_ceiling: string; frame_kind: string };
type DatasetItem = { dataset_version_id: string; evidence_classification?: string | null; synthetic_demo?: boolean | null };

/**
 * Series are read once, on first open, through the same GET-only authority proxy the pages use.
 * Evidence class is decided exactly as on the chart page; anything that cannot be joined to a
 * sealed dataset stays "provenance unverified" (fail closed).
 */
async function loadSeries(fixtureFlag: boolean): Promise<SeriesEntry[] | "UNAVAILABLE"> {
  try {
    const [catalogResponse, datasetResponse] = await Promise.all([
      fetch("/api/authorities?target=" + encodeURIComponent("/operator-dashboard/chart-series"), { cache: "no-store" }),
      fetch("/api/authorities?target=" + encodeURIComponent("/operator-dashboard/historical-datasets?limit=100&offset=0"), { cache: "no-store" }),
    ]);
    if (!catalogResponse.ok) return "UNAVAILABLE";
    const catalog = (await catalogResponse.json()) as { items?: CatalogItem[] };
    const datasets = datasetResponse.ok ? (((await datasetResponse.json()) as { items?: DatasetItem[] }).items ?? []) : [];
    return (catalog.items ?? []).map((item) => {
      const dataset = datasets.find((entry) => entry.dataset_version_id === item.dataset_version_id);
      const synthetic = seriesIsSynthetic(item, datasets as Parameters<typeof seriesIsSynthetic>[1], fixtureFlag);
      return {
        href: `/chart?series=${encodeURIComponent(item.manifest_hash)}`,
        title: item.instrument ? `${item.instrument} · ${item.label}` : item.label,
        detail: `${item.frame_kind} · ceiling ${item.tier_ceiling}`,
        evidence: evidenceClass(dataset?.evidence_classification, synthetic || dataset?.synthetic_demo === true),
      };
    });
  } catch {
    return "UNAVAILABLE";
  }
}

/** Ctrl/Cmd+K: jump to any page or catalogued market series. A native modal dialog, keyboard first. */
export function CommandPalette({ fixtureFlag }: { fixtureFlag: boolean }) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [series, setSeries] = useState<SeriesEntry[] | "UNAVAILABLE" | "LOADING" | null>(null);

  const open = useCallback(() => {
    if (!dialog.current || dialog.current.open) return;
    setQuery("");
    setActive(0);
    dialog.current.showModal();
    input.current?.focus();
    setSeries((current) => {
      if (current === null || current === "UNAVAILABLE") {
        loadSeries(fixtureFlag).then(setSeries);
        return "LOADING";
      }
      return current;
    });
  }, [fixtureFlag]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (dialog.current?.open) dialog.current.close(); else open();
      }
    }
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_PALETTE_EVENT, open);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener(OPEN_PALETTE_EVENT, open); };
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const pages: Item[] = allPages().filter((page) => pageMatches(page, query)).map((page) => {
      const Icon = WORKSPACE_ICONS[page.workspace.id];
      return {
        kind: "page", id: `page:${page.href}`, href: page.href, title: page.label,
        detail: `${page.workspace.label} · ${page.description}`, icon: <Icon aria-hidden="true" className="size-4" />,
      };
    });
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const seriesItems: Item[] = Array.isArray(series)
      ? series.filter((entry) => words.every((word) => `${entry.title} ${entry.detail} ${EVIDENCE_CLASS_LABEL[entry.evidence]} chart`.toLowerCase().includes(word)))
        .map((entry) => ({ kind: "series", id: `series:${entry.href}`, ...entry }))
      : [];
    const actions: Item[] = [{
      kind: "action", id: "action:theme", title: "Toggle light / dark theme", detail: "Display preference",
      run: () => applyTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light"),
    }].filter((action) => words.every((word) => `${action.title} theme appearance`.toLowerCase().includes(word))) as Item[];
    return [...pages, ...seriesItems, ...actions];
  }, [query, series]);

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

  const groups: Array<[string, Item["kind"]]> = [["Pages", "page"], ["Market series", "series"], ["Actions", "action"]];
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
          aria-label="Search pages and market series"
          placeholder="Search pages, instruments or datasets…"
          className="ui h-12 min-w-0 flex-1 border-0 bg-transparent text-sm text-fg outline-none placeholder:text-fg-subtle focus-visible:outline-none"
          autoComplete="off"
          spellCheck={false}
        />
        <Kbd>Esc</Kbd>
      </div>
      <div id={listId} role="listbox" aria-label="Results" className="scroll-thin max-h-[min(60vh,440px)] overflow-y-auto p-1.5">
        {groups.map(([heading, kind]) => {
          const groupItems = items.filter((item) => item.kind === kind);
          const loadingNote = kind === "series" && (series === "LOADING" || series === "UNAVAILABLE")
            ? (series === "LOADING" ? "Loading catalogued series…" : "Market series are unavailable right now.") : null;
          if (!groupItems.length && !loadingNote) return null;
          return (
            <div key={kind} role="group" aria-label={heading} className="mb-1">
              <div className="px-2.5 pb-1 pt-2 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{heading}</div>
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
                      "flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-2",
                      selected ? "bg-accent-soft text-fg" : "text-fg-muted",
                    )}
                  >
                    <span className="flex size-7 shrink-0 items-center justify-center rounded-md border border-line bg-surface-2 text-fg-muted">
                      {item.kind === "page" ? item.icon : item.kind === "series" ? <ChartCandlestick aria-hidden="true" className="size-4" /> : <Moon aria-hidden="true" className="size-4" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium text-fg">{item.title}</span>
                      <span className="block truncate text-2xs text-fg-subtle">{item.detail}</span>
                    </span>
                    {item.kind === "series" ? (
                      <span className={cn("shrink-0 rounded-sm border px-1.5 py-px text-2xs font-semibold", TONE_CLASS[EVIDENCE_TONE[item.evidence]])}>
                        {EVIDENCE_CLASS_LABEL[item.evidence]}
                      </span>
                    ) : null}
                    {selected ? <CornerDownLeft aria-hidden="true" className="size-3.5 shrink-0 text-fg-subtle" /> : <ArrowRight aria-hidden="true" className="size-3.5 shrink-0 opacity-0" />}
                  </div>
                );
              })}
            </div>
          );
        })}
        {items.length === 0 && series !== "LOADING" ? (
          <div className="px-3 py-6 text-center text-xs text-fg-subtle" role="status">No page or series matches “{query}”.</div>
        ) : null}
      </div>
      <div className="flex items-center gap-3 border-t border-line-subtle px-3.5 py-2 text-2xs text-fg-subtle">
        <span className="flex items-center gap-1"><Kbd>↑</Kbd><Kbd>↓</Kbd> move</span>
        <span className="flex items-center gap-1"><Kbd>Enter</Kbd> open</span>
        <span className="ml-auto">Historical data only · nothing here places orders</span>
      </div>
    </dialog>
  );
}
