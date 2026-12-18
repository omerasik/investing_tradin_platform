export default function Loading() {
  return (
    <div className="workspace-container" role="status" aria-live="polite" aria-busy="true" data-testid="explorer-loading">
      <p className="ui m-0 text-xs text-fg-muted">Loading recorded evidence&hellip;</p>
      <div className="mt-3 grid gap-3" aria-hidden="true">
        <div className="h-16 animate-pulse rounded-lg border border-line bg-surface-inset" />
        <div className="h-72 animate-pulse rounded-lg border border-line bg-surface-inset" />
        <div className="h-48 animate-pulse rounded-lg border border-line bg-surface-inset" />
      </div>
    </div>
  );
}
