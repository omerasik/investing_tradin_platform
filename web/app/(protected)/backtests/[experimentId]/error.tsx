"use client";

import React from "react";
import { Button } from "../../../components/ui/button";
import { StateNotice } from "../../../components/ui/panel";

export default function ExplorerError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="workspace-container" data-testid="explorer-error">
      <h1 className="ui m-0 mb-4 text-xl font-semibold text-fg">Trade Explorer</h1>
      <StateNotice tone="warning" role="alert" title="This page could not be shown">
        Nothing was changed. {error.digest ? `Error reference: ${error.digest}.` : null}
      </StateNotice>
      <Button onClick={reset} className="mt-3">Try again</Button>
    </div>
  );
}
