import React from "react";
import { FlaskConical } from "lucide-react";

/** Marks a page showing generated example records, in one line. */
export function DemoEvidenceBanner({
  message = "These records were generated to test the platform. They are not market data and support no decision.",
}: {
  message?: string;
}) {
  return (
    <div className="ui mb-4 flex items-start gap-2.5 rounded-md bg-warning-soft px-3.5 py-2.5 text-sm" role="status" aria-label="Synthetic Demo Evidence Banner">
      <FlaskConical aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning-fg" />
      <p className="ui m-0 text-fg-muted"><strong className="font-semibold text-warning-fg">Synthetic demo evidence.</strong> {message}</p>
    </div>
  );
}
