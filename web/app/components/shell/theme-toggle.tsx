"use client";

import { useState } from "react";
import { Moon, Sun } from "lucide-react";
import { THEME_COOKIE, preferenceCookie, type Theme } from "../../lib/preferences";

export function applyTheme(next: Theme) {
  document.documentElement.dataset.theme = next;
  document.cookie = preferenceCookie(THEME_COOKIE, next, location.protocol === "https:");
  window.dispatchEvent(new CustomEvent("tip:theme", { detail: next }));
}

/** Dark/light switch; the choice is stored in a display cookie so the server renders it next time. */
export function ThemeToggle({ initial }: { initial: Theme }) {
  const [theme, setTheme] = useState<Theme>(initial);
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      onClick={() => { applyTheme(next); setTheme(next); }}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
      className="ui inline-flex size-8 cursor-pointer items-center justify-center rounded-md border border-transparent bg-transparent p-0 text-fg-subtle hover:bg-surface-2 hover:text-fg"
    >
      {theme === "dark" ? <Sun aria-hidden="true" className="size-4" /> : <Moon aria-hidden="true" className="size-4" />}
    </button>
  );
}
