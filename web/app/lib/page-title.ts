import type { Metadata } from "next";
import { readLocale } from "../../i18n/locale-server";
import { translateTurkish } from "../../i18n/translate";

/** A page's title in the reader's language: ``export const generateMetadata = titled("Settings");``. */
export function inReaderLanguage(text: string): Promise<string> {
  return readLocale().then((locale) => (locale === "tr" ? translateTurkish(text) : text));
}

export const titled = (title: string) => async (): Promise<Metadata> => ({ title: await inReaderLanguage(title) });
