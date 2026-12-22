/** One line on what a page can and cannot do. */
export function SafetyBanner({
  message = "Read only. This page cannot place an order, change a limit or contact a broker.",
}: {
  message?: string;
}) {
  return <p className="ui mb-4 mt-0 text-sm text-fg-muted" role="status" aria-label="Safety Boundary">{message}</p>;
}
