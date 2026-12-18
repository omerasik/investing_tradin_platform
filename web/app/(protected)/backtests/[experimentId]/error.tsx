"use client";

import React from "react";

export default function ExplorerError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="workspace-container" role="alert" data-testid="explorer-error">
      <div className="ui rounded-lg border border-negative/35 bg-negative-soft p-4 text-xs">
        <h1 className="m-0 text-sm font-semibold text-fg">The Trade Explorer could not be rendered</h1>
        <p className="mt-1 text-fg-muted">No evidence was changed. {error.digest ? `Reference ${error.digest}.` : null}</p>
        <button type="button" onClick={reset} className="filter-apply-btn mt-3">Retry</button>
      </div>
    </div>
  );
}
