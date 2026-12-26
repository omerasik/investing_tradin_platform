"use client";

import { createContext, createElement, type ReactNode } from "react";
import type { Locale } from "./translate";

export const LocaleContext = createContext<Locale>("en");
export function LocaleProvider({ locale, children }: { locale: Locale; children: ReactNode }) {
  return createElement(LocaleContext, { value: locale }, children);
}
