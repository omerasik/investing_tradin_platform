"use client";

import { useContext, type ElementType } from "react";
import { inLocale } from "./element";
import { LocaleContext } from "./locale-context";

/** ``extra`` holds props given later by cloneElement, which belong to the element itself. */
export function Text({ tag, given, ...extra }: { tag: ElementType; given: Record<string, unknown> }) {
  return inLocale(useContext(LocaleContext), tag, { ...given, ...extra });
}
