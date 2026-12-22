/**
 * Reads a design token as a concrete colour for canvas drawing (charts cannot read CSS variables).
 *
 * Tokens are written with ``light-dark()``, so the raw custom property is not a colour a canvas
 * library can parse. A hidden probe element resolves it against the theme in effect and returns
 * the browser's ``rgb()`` text. Only CSSOM properties are used, never an inline style attribute,
 * so the nonce-only style-src policy holds.
 */
let probe: HTMLSpanElement | null = null;

export function themeColor(name: string, fallback: string): string {
  if (!probe || !probe.isConnected) {
    probe = document.createElement("span");
    probe.hidden = true;
    document.body.append(probe);
  }
  probe.style.color = "";
  probe.style.color = `var(${name}, ${fallback})`;
  return getComputedStyle(probe).color || fallback;
}

/** The interface font, for axis labels drawn on a canvas. */
export function themeFont(): string {
  return getComputedStyle(document.body).fontFamily || "sans-serif";
}

/** The same colour with an alpha channel; text it cannot read is returned unchanged. */
export function withAlpha(color: string, alpha: number): string {
  const match = /^rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(color);
  return match ? `rgba(${match[1]}, ${match[2]}, ${match[3]}, ${alpha})` : color;
}

export const THEME_EVENT = "tip:theme";

/** Calls ``onChange`` when the reader switches theme or, on the system setting, when the system does. */
export function onThemeChange(onChange: () => void): () => void {
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  window.addEventListener(THEME_EVENT, onChange);
  system.addEventListener("change", onChange);
  return () => {
    window.removeEventListener(THEME_EVENT, onChange);
    system.removeEventListener("change", onChange);
  };
}
