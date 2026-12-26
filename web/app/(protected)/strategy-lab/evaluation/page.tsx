import Link from "next/link";
import React from "react";
import { EvaluationRules } from "../../../components/evaluation-rules/evaluation-rules";
import { buttonClass } from "../../../components/ui/button";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getRulebooks, getSavedTest, getStrategyLog, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { isGenerated, isUuid, marketsOf, type SavedTest } from "../../../lib/strategy-log";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Evaluation rules");
export const dynamic = "force-dynamic";

const option = (test: SavedTest) => ({ id: test.test_id, label: `${test.name} (${marketsOf(test)}, ${test.result.data.timeframe})`, market: marketsOf(test), synthetic: isGenerated(test) });

/** What a saved strategy would have done under the rules of a prop firm's evaluation. */
export default async function EvaluationRulesPage({ searchParams }: { searchParams?: Promise<{ test?: string }> }) {
  const ctx = await getWorkspaceContext();
  const asked = (await searchParams)?.test ?? "";
  const [log, books] = await Promise.all([getStrategyLog(ctx, 0), getRulebooks(ctx)]);
  const listed = log.state === "AVAILABLE" ? log.value.tests : [];
  // The list holds the latest tests. An older one comes from the link on its own page.
  const older = isUuid(asked) && !listed.some((test) => test.test_id === asked) ? await getSavedTest(ctx, asked) : null;
  const tests = [...listed, ...(older?.state === "AVAILABLE" && older.value.test.status !== "VOIDED" ? [older.value.test] : [])].map(option);
  return (
    <div className="workspace-container" data-testid="evaluation-rules-page">
      <WorkspaceToolbar title="Evaluation rules" subtitle="How a saved strategy would have done under the rules of a prop firm. This is a calculation only. Nothing is traded." />
      {tests.length && books.state !== "AVAILABLE" ? <StateNotice tone="warning" title="Your saved rules could not be read" role="status">{unreadText(books)} You can still type rules and calculate.</StateNotice> : null}
      {tests.length ? <EvaluationRules tests={tests} books={books.state === "AVAILABLE" ? books.value : null} chosen={tests.some((test) => test.id === asked) ? asked : ""} />
        : log.state !== "AVAILABLE" ? <StateNotice tone="warning" title="Your saved tests could not be read" role="status">{unreadText(log)} Reload the page to try again.</StateNotice>
          : <StateNotice title="You need a saved test first">
            <p className="ui m-0 mb-3">Test a strategy in the builder and save the result. Then you can try it here under the rules of a firm.</p>
            <Link href="/strategy-lab/builder" className={buttonClass({ variant: "primary" })}>Open the builder</Link>
          </StateNotice>}
    </div>
  );
}
