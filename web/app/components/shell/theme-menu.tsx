"use client";

import { useSyncExternalStore } from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import {
  DENSITY_COOKIE, MARKET_COLORS_COOKIE, THEME_COOKIE, parseTheme, preferenceCookie,
  type Density, type MarketColors, type Theme,
} from "../../lib/preferences";
import { THEME_EVENT } from "../../lib/theme-colors";

function store(name: string, value: string) {
  document.cookie = preferenceCookie(name, value, location.protocol === "https:");
  window.dispatchEvent(new CustomEvent(THEME_EVENT));
}

export function applyTheme(next: Theme) {
  if (next === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = next;
  store(THEME_COOKIE, next);
}

export function applyDensity(next: Density) {
  document.documentElement.dataset.density = next;
  store(DENSITY_COOKIE, next);
}

export function applyMarketColors(next: MarketColors) {
  document.documentElement.dataset.marketColors = next;
  store(MARKET_COLORS_COOKIE, next);
}

const NEXT: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };
const VIEW: Record<Theme, { icon: typeof Sun; label: string }> = {
  system: { icon: Monitor, label: "system" }, light: { icon: Sun, label: "light" }, dark: { icon: Moon, label: "dark" },
};

function subscribe(onChange: () => void) {
  window.addEventListener(THEME_EVENT, onChange);
  return () => window.removeEventListener(THEME_EVENT, onChange);
}

/** The theme in effect, kept in step with every control that can change it. */
export function useTheme(initial: Theme): Theme {
  return useSyncExternalStore(subscribe, () => parseTheme(document.documentElement.dataset.theme), () => initial);
}

/** One button cycling system, light and dark; the choice is stored in a display cookie. */
export function ThemeButton({ initial }: { initial: Theme }) {
  const theme = useTheme(initial);
  const next = NEXT[theme];
  const Icon = VIEW[theme].icon;
  const label = `Theme: ${VIEW[theme].label}. Switch to ${VIEW[next].label}`;
  return (
    <button
      type="button"
      onClick={() => applyTheme(next)}
      aria-label={label}
      title={label}
      className="ui inline-flex size-8 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent p-0 text-fg-muted hover:bg-surface-2 hover:text-fg"
    >
      <Icon aria-hidden="true" className="size-4" />
    </button>
  );
}
