"use client";

import React, { useRef, useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { X } from "lucide-react";
import { cn } from "../../lib/cn";
import { isChosen, saveProblem, screenHref, type SavedScreens, type Screen } from "../../lib/saved-screens";
import { Button } from "../ui/button";
import { inputClass } from "../ui/number-field";

async function send(body: Record<string, unknown>): Promise<{ status: number; body: unknown }> {
  try {
    const response = await fetch("/api/personal-saved-screens", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return { status: response.status, body: await response.json().catch(() => null) };
  } catch { return { status: 0, body: null }; }
}

/** The saved screens as links, and saving the open one under a name. Nothing is assumed saved without the server's answer. */
export function SavedScreensBar({ saved, current }: { saved: SavedScreens | null; current: Screen }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [name, setName] = useState<string | null>(null);
  const [inUse, setInUse] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  if (!saved) return <p className="ui m-0 mb-4 text-xs text-fg-muted" data-testid="saved-screens-unavailable">Your saved screens could not be read.</p>;

  const here = screenHref(current);
  const open = saved.screens.find((item) => screenHref(item.screen) === here);
  const canSave = isChosen(current) && !open;
  if (saved.screens.length === 0 && !canSave) return null;

  const close = () => { setName(null); setInUse(null); setProblem(null); setTimeout(() => opener.current?.focus()); };
  // The buttons stay enabled while a request runs, so the keyboard keeps its place; a second press does nothing.
  const save = (replace: boolean) => pending ? undefined : startTransition(async () => {
    const answer = await send({ action: "save", name, screen: current, replace });
    if (answer.status === 409) { setInUse(name); setProblem(null); nameInput.current?.focus(); return; }
    if (answer.status !== 200) { setProblem(saveProblem(answer.status, answer.body, saved.maximum)); return; }
    startTransition(() => { setName(null); setInUse(null); setProblem(null); router.refresh(); });
  });
  const remove = (target: string) => pending ? undefined : startTransition(async () => {
    const answer = await send({ action: "remove", name: target });
    if (answer.status !== 200) { setProblem("Not removed. Try again."); return; }
    startTransition(() => { setRemoving(null); setProblem(null); router.refresh(); });
  });

  return (
    <section aria-label="Saved screens" className="ui mb-4 grid gap-2" data-testid="saved-screens">
      <div className="flex flex-wrap items-center gap-2">
        {saved.screens.length > 0 ? <span className="text-xs font-medium text-fg-muted">Saved screens</span> : null}
        <ul className="contents">
          {saved.screens.map((item) => {
            const active = item === open;
            return (
              <li key={item.name} className={cn("ui inline-flex h-8 max-w-full items-center rounded-md border bg-surface text-sm", active ? "border-accent-solid" : "border-line")}>
                <Link href={screenHref(item.screen)} aria-current={active ? "page" : undefined} title={item.name} translate="no" className="ui min-w-0 truncate py-1 pl-2.5 pr-1 text-fg no-underline hover:text-accent-fg">{item.name}</Link>
                <button type="button" aria-label={`Remove saved screen ${item.name}`} onClick={() => { setRemoving(item.name); setProblem(null); }}
                  className="ui mr-1 grid size-6 shrink-0 cursor-pointer place-items-center rounded-sm border-0 bg-transparent p-0 text-fg-muted hover:bg-surface-2 hover:text-fg"><X aria-hidden="true" className="size-3.5" /></button>
              </li>
            );
          })}
        </ul>
        {canSave && name === null ? <button type="button" ref={opener} onClick={() => { setName(""); setRemoving(null); setProblem(null); }} data-testid="save-screen"
          className="ui h-8 cursor-pointer rounded-md border border-dashed border-line-strong bg-transparent px-3 text-sm text-fg-muted hover:text-fg">Save this screen</button> : null}
      </div>
      {canSave && name !== null ? (
        <form className="flex flex-wrap items-end gap-2" aria-label="Save this screen" onSubmit={(event) => { event.preventDefault(); save(false); }}
          onKeyDown={(event) => { if (event.key === "Escape") close(); }}>
          <label className="ui flex min-w-0 flex-col gap-1 text-xs font-medium text-fg-muted">Name of the screen
            <input ref={nameInput} autoFocus value={name} maxLength={60} autoComplete="off" onChange={(event) => { setName(event.target.value); setInUse(null); }} className={cn(inputClass, "h-8 w-64 max-w-full border-line")} data-testid="screen-name" />
          </label>
          {inUse === null ? <Button key="save" type="submit" variant="primary" disabled={!name.trim()} data-testid="screen-save">Save</Button>
            : <Button key="replace" variant="primary" onClick={() => save(true)} data-testid="screen-replace">Replace it</Button>}
          <Button variant="ghost" onClick={close}>Cancel</Button>
          <p role="status" className="ui m-0 basis-full text-xs text-fg-muted">{inUse !== null ? `You already have a screen called "${inUse}".` : "Saves the conditions, not the results. It always opens with the latest figures."}</p>
        </form>
      ) : null}
      {removing !== null ? (
        <p className="ui m-0 flex flex-wrap items-center gap-2 text-sm text-fg" role="group" aria-label="Confirm removal">
          Remove the saved screen &quot;{removing}&quot;?
          <Button autoFocus onClick={() => remove(removing)} data-testid="screen-remove">Remove</Button>
          <Button variant="ghost" onClick={() => { setRemoving(null); setProblem(null); }}>Keep it</Button>
        </p>
      ) : null}
      {problem ? <p role="alert" className="ui m-0 text-xs text-negative-fg">{problem}</p> : null}
    </section>
  );
}
