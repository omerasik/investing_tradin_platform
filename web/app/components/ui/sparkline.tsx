import { cn } from "../../lib/cn";

/**
 * A small line of recorded values, oldest first. Shape only: the numbers it is drawn from are shown
 * beside it as exact text, and floats here only place pixels. A null breaks the line; it is never bridged.
 */
export function Sparkline({ values, label, className, width = 120, height = 28 }: {
  values: readonly (number | null)[]; label: string; className?: string; width?: number; height?: number;
}) {
  const known = values.filter((value): value is number => value !== null && Number.isFinite(value));
  if (known.length < 2) return <span className="text-xs text-fg-subtle">Not enough history</span>;
  const low = Math.min(...known);
  const span = Math.max(...known) - low || 1;
  const pad = 2;
  const x = (index: number) => pad + (index * (width - 2 * pad)) / (values.length - 1);
  const y = (value: number) => height - pad - ((value - low) * (height - 2 * pad)) / span;
  const at = (index: number) => { const value = values[index]; return value !== null && value !== undefined && Number.isFinite(value) ? value : null; };
  const path = values.map((_, index) => {
    const value = at(index);
    return value === null ? "" : `${index > 0 && at(index - 1) !== null ? "L" : "M"}${x(index).toFixed(1)} ${y(value).toFixed(1)}`;
  }).join("");
  const last = values.at(-1);
  return (
    <svg role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} width={width} height={height} className={cn("block", className)}>
      <path d={path} fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" strokeLinecap="round" />
      {typeof last === "number" ? <circle cx={x(values.length - 1)} cy={y(last)} r="2" fill="currentColor" /> : null}
    </svg>
  );
}
