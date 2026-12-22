import Link from "next/link";
import React from "react";
import { cn } from "../lib/cn";
import { EVIDENCE_CLASS_BADGE, EVIDENCE_CLASS_LABEL, EVIDENCE_CLASS_SHORT, evidenceClass } from "../lib/evidence-class";
import { readableTimestamp } from "../lib/format-decimal";

/**
 * The list-and-detail layout of the research pages: a short list to pick from and one record with
 * room to read. Presentation only: values are shown as recorded, and a missing one says so.
 */
export function BrowseLayout({ list, children }: { list: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(17rem,22rem)_minmax(0,1fr)]">
      {list}
      {children}
    </div>
  );
}

export type BrowseItem = {
  id: string;
  href: string;
  title: React.ReactNode;
  /** The link's own name when the title alone does not say what opens. */
  label?: string;
  note?: React.ReactNode;
  /** Short state or date on the right. */
  aside?: React.ReactNode;
};

export function BrowseList({ title, items, selectedId, empty, footer }: {
  title: string; items: BrowseItem[]; selectedId?: string; empty: React.ReactNode; footer?: React.ReactNode;
}) {
  return (
    <section aria-label={title} className="ui min-w-0 rounded-lg border border-line bg-surface">
      <h2 className="ui m-0 border-b border-line-subtle px-4 py-3 text-base font-semibold text-fg">{title}</h2>
      {items.length > 0 ? (
        // On a phone the list stays short, so the record below it is within reach.
        <ul className="scroll-thin relative m-0 max-h-72 list-none divide-y divide-line-subtle overflow-y-auto p-0 lg:max-h-[calc(100vh-14rem)]">
          {items.map((item) => {
            const selected = item.id === selectedId;
            return (
              <li key={item.id}>
                <Link href={item.href} scroll={false} aria-label={item.label} aria-current={selected ? "true" : undefined}
                  className={cn("ui flex items-start justify-between gap-3 px-4 py-2.5 text-fg no-underline transition-colors hover:bg-surface-2",
                    selected && "bg-accent-soft hover:bg-accent-soft")}>
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">{item.title}</span>
                    {item.note ? <span className="mt-0.5 block text-xs text-fg-muted">{item.note}</span> : null}
                  </span>
                  {item.aside ? <span className="shrink-0 text-right text-xs text-fg-muted">{item.aside}</span> : null}
                </Link>
              </li>
            );
          })}
        </ul>
      ) : <div className="px-4 py-4 text-sm text-fg-muted">{empty}</div>}
      {footer}
    </section>
  );
}

/** The selected record. ``label`` names the region for assistive technology. */
export function RecordView({ label, title, badges, note, actions, children }: {
  label: string; title: React.ReactNode; badges?: React.ReactNode; note?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <article aria-label={label} className="ui min-w-0 rounded-lg border border-line bg-surface">
      <header className="ui flex flex-wrap items-start justify-between gap-x-6 gap-y-3 border-b border-line-subtle px-5 py-4">
        <div className="min-w-0 max-w-[80ch] flex-1 basis-72">
          <h2 className="ui m-0 text-lg font-semibold text-fg">{title}</h2>
          {note ? <p className="ui m-0 mt-1 text-sm text-fg-muted">{note}</p> : null}
          {badges ? <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5">{badges}</div> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </header>
      <div className="flex flex-col gap-6 px-5 py-5">{children}</div>
    </article>
  );
}

export function RecordSection({ title, description, children, className, level = 3, id }: {
  title: React.ReactNode; description?: React.ReactNode; children: React.ReactNode; className?: string;
  /** 2 when the section is not inside a record of its own. */
  level?: 2 | 3; id?: string;
}) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <section id={id} className={cn("min-w-0", id && "scroll-mt-16", className)}>
      <Heading className="ui m-0 text-base font-semibold text-fg">{title}</Heading>
      {description ? <p className="ui m-0 mt-0.5 max-w-[80ch] text-xs text-fg-muted">{description}</p> : null}
      <div className="mt-2.5 text-sm">{children}</div>
    </section>
  );
}

/** The parts of one record as links, so each part has its own address and only the open one is loaded. */
export function RecordTabs({ label, items }: { label: string; items: { href: string; text: string; active: boolean }[] }) {
  return (
    <nav aria-label={label} className="-mx-5 -mt-5 border-b border-line-subtle">
      <ul className="scroll-thin m-0 flex list-none items-stretch overflow-x-auto px-3">
        {items.map((item) => (
          <li key={item.text} className="shrink-0">
            <Link href={item.href} scroll={false} aria-current={item.active ? "page" : undefined}
              className={cn("ui relative flex h-10 items-center px-2.5 text-sm no-underline", item.active ? "font-semibold text-fg" : "text-fg-muted hover:text-fg")}>
              {item.text}
              {item.active ? <span aria-hidden="true" className="absolute inset-x-2.5 bottom-0 h-0.5 bg-accent" /> : null}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export type Fact = { label: string; value: React.ReactNode };

/** Labelled values without boxes. A value that was never recorded reads "Not recorded". */
export function Facts({ items }: { items: Fact[] }) {
  return (
    <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-3 xl:grid-cols-3">
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <dt className="ui text-xs text-fg-muted">{item.label}</dt>
          <dd className="ui num m-0 mt-0.5 break-words text-sm text-fg">{item.value ?? <Missing />}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Missing({ children = "Not recorded" }: { children?: React.ReactNode }) {
  return <span className="text-fg-muted">{children}</span>;
}

/** A plain list of recorded sentences. */
export function PointList({ items, empty }: { items: readonly React.ReactNode[]; empty: string }) {
  if (items.length === 0) return <p className="ui m-0 text-fg-muted">{empty}</p>;
  return (
    <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 marker:text-fg-subtle">
      {items.map((item, index) => <li key={index} className="ui">{item}</li>)}
    </ul>
  );
}

/** A recorded instant in readable UTC. The exact value stays in the tooltip and ``dateTime``. */
export function When({ value, dateOnly = false, missing }: { value: string | null | undefined; dateOnly?: boolean; missing?: string }) {
  if (!value) return <Missing>{missing}</Missing>;
  const text = readableTimestamp(value)?.text ?? value;
  return <time dateTime={value} title={value} className={dateOnly ? "whitespace-nowrap" : "sm:whitespace-nowrap"}>{dateOnly ? text.split(",")[0] : text}</time>;
}

/** Where a record's evidence comes from, in one word. The full class and the recorded code are in the tooltip. */
export function OriginBadge({ classification, syntheticFlag }: { classification: string | null | undefined; syntheticFlag?: boolean }) {
  const kind = evidenceClass(classification, syntheticFlag);
  return (
    <span className={cn(EVIDENCE_CLASS_BADGE[kind], "w-fit min-w-0 shrink-0 whitespace-nowrap")} data-evidence-class={kind} title={`${EVIDENCE_CLASS_LABEL[kind]}${classification ? ` (${classification})` : ""}`}>
      {EVIDENCE_CLASS_SHORT[kind]}
    </span>
  );
}

/** A page link that keeps the given filters and drops the empty ones. */
export function hrefWith(path: string, params: Record<string, string | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value) query.set(key, value);
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

/** A filter value from the address. "ALL" and blanks mean the filter is off. */
export function chosen(value: string | undefined): string | undefined {
  const text = value?.trim();
  return text && text !== "ALL" ? text : undefined;
}

/**
 * A recorded share between 0 and 1 as a labelled bar with its value. The width is drawing only; the
 * text is the recorded value, and one that is missing or outside the range is drawn as an empty bar.
 */
export function ShareBar({ label, value, text, name }: { label: React.ReactNode; value: string | null; text: React.ReactNode; name: string }) {
  const numeric = value === null ? NaN : Number(value);
  const width = numeric >= 0 && numeric <= 1 ? Math.round(numeric * 1000) / 10 : 0;
  return (
    <div className="grid grid-cols-[6rem_minmax(0,1fr)_4.5rem] sm:grid-cols-[9rem_minmax(0,1fr)_4.5rem] items-center gap-3 py-1">
      <span className="text-sm text-fg-muted">{label}</span>
      <svg viewBox="0 0 100 8" preserveAspectRatio="none" role="img" aria-label={name} className="h-2 w-full">
        <rect width="100" height="8" rx="1" className="fill-surface-3" />
        <rect width={width} height="8" rx="1" className="fill-accent" />
      </svg>
      <span className="num text-right text-sm font-medium" title={value ?? undefined}>{text}</span>
    </div>
  );
}
