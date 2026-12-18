import React from "react";
import { readableTimestamp } from "../../lib/format-decimal";

/** A readable UTC time; the original timestamp is kept in `dateTime` and the tooltip. Unparseable text is shown as recorded. */
export function Timestamp({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="xv-missing">UNAVAILABLE</span>;
  const readable = readableTimestamp(value);
  if (!readable) return <span className="num" title="Recorded text, not a recognised timestamp">{value}</span>;
  return <time dateTime={readable.iso} title={`Recorded: ${readable.iso}`} className="ts">{readable.text}</time>;
}
