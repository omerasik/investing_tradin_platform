import Link from "next/link";
import { RESEARCH_WORKFLOW, type ResearchWorkflowStep } from "./research-workflow";
import { cn } from "../lib/cn";

/** The workflow stepper at the top of each research screen: where you are and where to go next. */
export function ResearchWorkflowNav({ current, hrefs = {}, notes = {} }: { current: ResearchWorkflowStep["id"];
  hrefs?: Partial<Record<ResearchWorkflowStep["id"], string | null>>;
  /** Why a step without a link has none, when that is more precise than "unavailable". */
  notes?: Partial<Record<ResearchWorkflowStep["id"], string>> }) {
  const currentIndex = RESEARCH_WORKFLOW.findIndex((step) => step.id === current);
  return (
    <nav aria-label="Research workflow" className="research-workflow mb-4">
      <ol className="m-0 grid list-none grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line-subtle p-0 md:grid-cols-4">
        {RESEARCH_WORKFLOW.map((step, index) => {
          const active = step.id === current;
          const href = hrefs[step.id] === undefined ? step.href : hrefs[step.id];
          const label = (
            <>
              <span className="flex items-center gap-2">
                <span aria-hidden="true" className={cn(
                  "flex size-5 shrink-0 items-center justify-center rounded-full border text-2xs font-semibold",
                  active ? "border-accent-solid bg-accent-solid text-white" : index < currentIndex ? "border-accent/50 text-accent-fg" : "border-line-strong text-fg-subtle",
                )}>{index + 1}</span>
                <span className="research-workflow-label truncate text-xs font-semibold">{index + 1}. {step.label}</span>
              </span>
              <span className="research-workflow-kind mt-0.5 block truncate pl-7 text-2xs text-fg-subtle">
                {href === null ? notes[step.id] ?? "Unavailable for this selection" : step.kind}
              </span>
            </>
          );
          return (
            <li key={step.id} className={cn("min-w-0 bg-surface", active && "active")}>
              {href ? (
                <Link href={href} aria-current={active ? "page" : undefined}
                  className={cn("block h-full px-3 py-2 no-underline transition-colors hover:bg-surface-2",
                    active ? "bg-accent-soft text-fg" : "text-fg-muted")}>
                  {label}
                </Link>
              ) : (
                <span aria-disabled="true" aria-current={active ? "page" : undefined}
                  className={cn("block h-full px-3 py-2", active ? "bg-accent-soft text-fg" : "text-fg-subtle")}>{label}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
