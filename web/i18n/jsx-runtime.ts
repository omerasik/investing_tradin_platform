/**
 * React's own JSX functions with one addition: an element that holds readable text is rendered through ``Text``, which knows
 * the language of the reader. tsconfig.json names this file as the source of JSX, so every page and component is covered,
 * also the ones written later. Text that a person typed must stay as it is: give its element translate="no".
 */
import Link from "next/link";
import { Fragment, jsx as reactJsx, jsxs as reactJsxs } from "react/jsx-runtime";
import type { ElementType, Key } from "react";
import { isText, READABLE } from "./element";
import { Text } from "#i18n-text";

type Props = Record<string, unknown>;
const UNREADABLE = new Set(["script", "style", "code", "pre", "textarea"]);

function readable(type: unknown, props: Props): boolean {
  if (typeof type === "string" ? UNREADABLE.has(type) : type !== Fragment && type !== Link) return false;
  // translate="no" covers the elements below too, so the element itself must know the language.
  if (typeof type === "string" && props.translate === "no") return true;
  const { children } = props;
  return isText(children) || (Array.isArray(children) && children.some(isText)) || (typeof type === "string" && READABLE.some((name) => isText(props[name])));
}

export const jsx = (type: ElementType, props: Props, key?: Key) =>
  readable(type, props) ? reactJsx(Text, { tag: type, given: props }, key) : reactJsx(type, props, key);
export const jsxs = (type: ElementType, props: Props, key?: Key) =>
  readable(type, props) ? reactJsx(Text, { tag: type, given: props }, key) : reactJsxs(type, props, key);
export { Fragment };
export type { JSX } from "react/jsx-runtime";
