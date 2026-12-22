import { ArrowDown, ArrowUp } from "lucide-react";
import { cn } from "../../lib/cn";
import { formatPercent, signOf } from "../../lib/format-decimal";

/** A signed percentage in the market colours. The sign and an arrow carry the direction, never colour alone. */
export function Change({ fraction, missing = "Not available", className }: { fraction: string | null; missing?: string; className?: string }) {
  const text = formatPercent(fraction);
  const sign = signOf(fraction);
  if (text === null || sign === null) return <span className={cn("text-fg-subtle", className)}>{missing}</span>;
  const Arrow = sign === "positive" ? ArrowUp : sign === "negative" ? ArrowDown : null;
  return (
    <span className={cn("num inline-flex items-center gap-1 whitespace-nowrap font-medium",
      sign === "positive" ? "text-up" : sign === "negative" ? "text-down" : "text-fg-muted", className)} title={fraction ?? undefined}>
      {Arrow ? <Arrow aria-hidden="true" className="size-3" strokeWidth={2.5} /> : null}
      {text}
    </span>
  );
}
