import { use, type ElementType } from "react";
import { inLocale } from "./element";
import { readLocale } from "./locale-server";

/** ``extra`` holds props given later by cloneElement, which belong to the element itself. */
export function Text({ tag, given, ...extra }: { tag: ElementType; given: Record<string, unknown> }) {
  return inLocale(use(readLocale()), tag, { ...given, ...extra });
}
