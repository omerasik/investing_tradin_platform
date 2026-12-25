import Link from "next/link";
import React from "react";
import { formatPrice, formatShare, readableTimestamp } from "../../lib/format-decimal";
import { figureText, turningPoints, unknownText, WORDS, type Figure, type Opportunities, type Opportunity, type Question } from "../../lib/investment-opportunities";
import { DataTable } from "../data-table";
import { Badge } from "../ui/badge";
import { buttonClass } from "../ui/button";
import { Panel, StateNotice } from "../ui/panel";

const dayText = (day: string): string => readableTimestamp(`${day}T00:00:00Z`)?.text.split(",")[0] ?? day;

function Line({ figure, question }: { figure: Figure; question: Question }) {
  const words = WORDS[figure.key];
  const said = figure.value === null ? unknownText(figure.reason)
    : figure.verdict === "FOR" ? words.good : figure.verdict === "AGAINST" ? words.bad
      : figure.verdict === "SAME" ? "just like the middle company" : unknownText(figure.reason);
  return (
    <li className="ui text-sm text-fg-muted">
      <span className="font-medium text-fg">{words.name}{figure.value !== null ? <span className="num"> {figureText(figure.key, figure.value)}</span> : null}</span>: {said}
      {figure.value !== null && question.middle !== null && figure.key !== "cash" ? <span className="num text-fg-subtle"> (middle {figureText(figure.key, question.middle)})</span> : null}
      {figure.day ? <span className="text-fg-subtle"> · {dayText(figure.day)}</span> : null}
    </li>
  );
}

function Side({ title, card, questions, verdicts }: { title: string; card: Opportunity; questions: readonly Question[]; verdicts: readonly string[] }) {
  const lines = card.figures.flatMap((figure, i) => (verdicts.includes(figure.verdict) ? [<Line key={figure.key} figure={figure} question={questions[i]} />] : []));
  return (
    <div className="min-w-0">
      <h3 className="ui m-0 mb-1.5 text-sm font-semibold text-fg">{title}</h3>
      {lines.length > 0 ? <ul className="ui m-0 grid list-none gap-1.5 p-0">{lines}</ul> : <p className="ui m-0 text-sm text-fg-subtle">Nothing</p>}
    </div>
  );
}

function Card({ card, questions, open }: { card: Opportunity; questions: readonly Question[]; open: boolean }) {
  const turns = turningPoints(card, questions);
  const company = encodeURIComponent(card.instrument_id);
  return (
    <details open={open} className="disclosure rounded-lg border border-line bg-surface" data-testid={`opportunity-${card.symbol}`}>
      <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
        <span className="num w-7 text-right text-fg-subtle">{card.place ?? "–"}</span>
        <span className="min-w-16 font-semibold text-fg">{card.symbol}</span>
        <Badge tone="positive">{card.speaks_for} for</Badge>
        <Badge tone="negative">{card.speaks_against} against</Badge>
        {card.unknown > 0 ? <Badge>{card.unknown} not known</Badge> : null}
        {card.close !== null ? <span className="num ml-auto text-sm text-fg-muted">{formatPrice(card.close)} {card.currency}</span> : null}
      </summary>
      <div className="grid gap-4 border-t border-line-subtle p-4">
        <div className="grid gap-4 md:grid-cols-2">
          <Side title="Speaks for it" card={card} questions={questions} verdicts={["FOR"]} />
          <Side title="Speaks against it" card={card} questions={questions} verdicts={["AGAINST"]} />
        </div>
        {card.figures.some((figure) => figure.verdict === "UNKNOWN" || figure.verdict === "SAME") ? <Side title="Says nothing either way" card={card} questions={questions} verdicts={["UNKNOWN", "SAME"]} /> : null}
        {turns.length > 0 ? (
          <div>
            <h3 className="ui m-0 mb-1.5 text-sm font-semibold text-fg">What would weaken this</h3>
            <ul className="ui m-0 list-disc pl-5 text-sm text-fg-muted">{turns.map((turn) => <li key={turn} className="num">{turn}</li>)}</ul>
          </div>
        ) : null}
        <p className="ui m-0 text-sm text-fg-muted">
          {card.deepest_fall !== null && card.close_day !== null ? `Deepest fall in the year to ${dayText(card.close_day)}: ${formatShare(card.deepest_fall, 1)}. ` : ""}
          Report of the year that ended {dayText(card.period_end)}. {card.status === "EXPIRED" ? "Expired" : "Valid"} {card.status === "EXPIRED" ? "since the next report was due on" : "until"} {dayText(card.expires_on)}.
        </p>
        <div className="flex flex-wrap gap-2">
          <Link href={`/instruments/${company}/fundamentals`} className={buttonClass()}>Company figures</Link>
          <Link href={`/valuation?instrument=${company}`} className={buttonClass()}>What is it worth?</Link>
          <Link href="/investments/ideas" className={buttonClass()}>Write down an idea</Link>
        </div>
      </div>
    </details>
  );
}

function Group({ title, note, cards, questions, first }: { title: string; note?: string; cards: readonly Opportunity[]; questions: readonly Question[]; first: boolean }) {
  if (cards.length === 0) return null;
  return (
    <section aria-label={title} className="grid gap-2">
      <h2 className="ui m-0 text-base font-semibold text-fg">{title}</h2>
      {note ? <p className="ui m-0 text-sm text-fg-muted">{note}</p> : null}
      {cards.map((card, i) => <Card key={card.instrument_id} card={card} questions={questions} open={first && i === 0} />)}
    </section>
  );
}

export function OpportunityList({ view }: { view: Opportunities }) {
  const of = (status: Opportunity["status"]) => view.companies.filter((card) => card.status === status);
  const { questions } = view;
  return (
    <div className="grid gap-5">
      <StateNotice tone="warning" title="A place to start reading, not advice to buy" role="note">
        This order was never tested against what the shares did later. It compares {view.companies.length} companies from different industries, and what is a normal debt or price differs by industry.
      </StateNotice>
      {of("RANKED").length === 0 ? <StateNotice title="No company has a place yet" role="status">A place needs an answer to at least five of the seven questions, and a middle needs five companies.</StateNotice> : null}
      <Group title="In order" cards={of("RANKED")} questions={questions} first />
      <Group title="Too little known" note="Fewer than five answers. Missing figures must not carry a company to the top." cards={of("TOO_LITTLE_KNOWN")} questions={questions} first={false} />
      <Group title="Expired" note="The next annual report was due, but it is not on file. These have no place and do not count for the middle." cards={of("EXPIRED")} questions={questions} first={false} />
      {view.without_report.length > 0 ? <p className="ui m-0 text-sm text-fg-muted">On file without an annual report: {view.without_report.join(", ")}.</p> : null}
      <Panel title="How the order is made" description="You can redo it by hand.">
        <div className="grid gap-3">
          <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted">
            Each company gets the same seven questions. Its figure is compared with the middle company: half of the companies lie above it, half below. The better side speaks for the company and the worse side against it. Free cash flow is compared with zero, and a loss speaks against the price.
            The order is the number for, minus the number against. Then more answers come first; companies that are still equal share a place. Every question counts the same.
          </p>
          <DataTable caption="The seven questions">
            <thead><tr><th scope="col">Question</th><th scope="col">Figure</th><th scope="col">Better</th><th scope="col" className="text-right">Middle</th><th scope="col" className="text-right">Companies with it</th></tr></thead>
            <tbody>{questions.map((question) => (
              <tr key={question.key}>
                <th scope="row">{WORDS[question.key].asks}</th><td>{WORDS[question.key].name}</td><td>{question.higher_is_better ? "Higher" : "Lower"}</td>
                <td className="num text-right">{question.middle === null ? "Too few" : figureText(question.key, question.middle)}</td><td className="num text-right">{question.companies}</td>
              </tr>
            ))}</tbody>
          </DataTable>
          <p className="ui m-0 text-xs text-fg-subtle">
            Company figures come from annual reports filed with the SEC. {view.price_provider ? `Prices are daily closes recorded from ${view.price_provider}${view.prices_invented ? " (invented)" : ""}, without dividends.` : "No recorded prices are connected, so the questions about the price have no answer."}
          </p>
        </div>
      </Panel>
    </div>
  );
}
