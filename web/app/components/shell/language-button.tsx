"use client";

import { useContext } from "react";
import { usePathname } from "next/navigation";
import { Languages } from "lucide-react";
import { LocaleContext } from "../../../i18n/locale-context";
import type { Locale } from "../../../i18n/translate";
import { LOCALE_COOKIE, preferenceCookie } from "../../lib/preferences";

/** Stores the language and shows the page again in it: the server writes most of the text. */
export function chooseLanguage(next: Locale) {
  document.cookie = preferenceCookie(LOCALE_COOKIE, next, location.protocol === "https:");
  window.location.reload();
}

/**
 * English and Türkçe, one press apart. A form, so that it works before the page's script has started too;
 * once it has, the page is simply loaded again with its query kept.
 */
export function LanguageButton() {
  const locale = useContext(LocaleContext);
  const pathname = usePathname();
  const next: Locale = locale === "tr" ? "en" : "tr";
  const label = locale === "tr" ? "TR: dil Türkçe. English'e geç" : "EN: language English. Switch to Türkçe";
  return (
    <form action="/api/language" method="POST" className="m-0" translate="no" onSubmit={(event) => { event.preventDefault(); chooseLanguage(next); }}>
      <input type="hidden" name="to" value={next} />
      <input type="hidden" name="back" value={pathname} />
      <button type="submit" aria-label={label} title={label} data-testid="language-button"
        className="ui inline-flex h-8 cursor-pointer items-center gap-1 rounded-md border-0 bg-transparent px-1.5 text-xs font-medium text-fg-muted hover:bg-surface-2 hover:text-fg">
        <Languages aria-hidden="true" className="size-4" />{locale === "tr" ? "TR" : "EN"}
      </button>
    </form>
  );
}
