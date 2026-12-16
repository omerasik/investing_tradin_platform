import { Clock } from "lucide-react";
import { utc } from "../lib/data-access";

export function PageHeader({
  eyebrow = "PRIVATE READ-ONLY OPERATOR WORKSPACE",
  title,
  asOfTime,
  children,
}: {
  eyebrow?: string;
  title: string;
  asOfTime?: string;
  children?: React.ReactNode;
}) {
  const renderedTime = asOfTime ?? new Date().toISOString();

  return (
    <header className="page-header ui mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
      <div className="min-w-0">
        <p className="page-header-eyebrow m-0 mb-1 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{eyebrow}</p>
        <h1 className="page-header-title m-0 text-xl font-semibold tracking-tight text-fg">{title}</h1>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <p className="page-header-meta m-0 flex items-center gap-1.5 text-2xs text-fg-subtle">
          <Clock aria-hidden="true" className="size-3.5" />
          Rendered evidence time:{" "}
          <time className="num font-mono text-fg-muted" dateTime={renderedTime}>{utc(renderedTime)}</time> UTC
        </p>
        {children ? <div className="page-header-actions">{children}</div> : null}
      </div>
    </header>
  );
}
