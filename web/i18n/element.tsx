/** The children and the readable attributes of one element in Turkish. Elements keep their identity, wherever the sentence puts them. */
import { cloneElement, isValidElement, type ElementType, type ReactNode } from "react";
import { jsx, jsxs } from "react/jsx-runtime";
import { LocaleProvider } from "./locale-context";
import { hasLetters, HOLE, HOLE_PATTERN, translateTurkish, type Locale } from "./translate";

export const READABLE = ["aria-label", "title", "placeholder", "alt", "aria-description", "aria-roledescription", "aria-valuetext", "label"] as const;
type Props = Record<string, unknown> & { children?: ReactNode };

export const isText = (value: unknown): value is string => typeof value === "string" && hasLetters(value);

export function turkishChildren(children: ReactNode): ReactNode {
  if (typeof children === "string") return translateTurkish(children);
  if (!Array.isArray(children) || !children.some(isText)) return children;
  const holes: ReactNode[] = [];
  const sentence = (children as ReactNode[]).map((child, i) => {
    if (typeof child === "string" || typeof child === "number" || typeof child === "bigint") return String(child);
    if (child === null || child === undefined || typeof child === "boolean") return "";
    // The key keeps an element's state when a neighbour comes, goes or changes its place in the sentence.
    holes.push(isValidElement(child) && child.key === null ? cloneElement(child, { key: `t${i}` }) : child);
    return String.fromCharCode(HOLE + holes.length - 1);
  }).join("");
  const split = (text: string) => text.split(HOLE_PATTERN);
  const whole = translateTurkish(sentence);
  // No sentence like this: at least the parts between the elements.
  const parts = split(whole === sentence ? split(sentence).map((part) => translateTurkish(part)).join("") : whole);
  return parts.filter((part) => part !== "").map((part) => {
    const hole = part.charCodeAt(0) - HOLE;
    return part.length === 1 && hole >= 0 && hole < holes.length ? holes[hole] : part;
  });
}

type Wrapped = { tag: ElementType; given: Props };
const isWrapped = (props: unknown): props is Wrapped =>
  typeof props === "object" && props !== null && "tag" in props && "given" in props && Object.keys(props).length >= 2;

/**
 * The children of an element with translate="no", with every element below it also as written: what a person typed (a note,
 * a name) and what a provider sent stay as they are, also inside the elements they are put in. Components written in the same
 * file are reached here; a client component below reads English from the context. A server component that renders its own text
 * is not reached: give its element translate="no" itself.
 */
export function asWritten(children: ReactNode): ReactNode {
  const one = (child: ReactNode): ReactNode => {
    if (!isValidElement(child)) return child;
    const props = child.props as Props;
    if (typeof child.type === "function" && isWrapped(props)) {
      const { tag, given, ...extra } = props as Wrapped & Props;
      const plain = { ...given, ...extra };
      return (Array.isArray(plain.children) ? jsxs : jsx)(tag, { ...plain, children: asWritten(plain.children as ReactNode) }, child.key ?? undefined);
    }
    return "children" in props ? cloneElement(child, undefined, ...([] as ReactNode[]).concat(asWritten(props.children) as ReactNode)) : child;
  };
  return Array.isArray(children) ? children.map(one) : one(children);
}

/** The element as written, or in Turkish. Children that came as a list stay a list without keys of their own, as JSX made them. */
export function inLocale(locale: Locale, Tag: ElementType, props: Props): ReactNode {
  const make = (given: Props) => (Array.isArray(given.children) ? jsxs : jsx)(Tag, given);
  if (locale === "en") return make(props);
  if (props.translate === "no") {
    const element = make("children" in props ? { ...props, children: asWritten(props.children) } : props);
    return jsx(LocaleProvider, { locale: "en", children: element });
  }
  const given: Props = { ...props };
  if (typeof Tag === "string") for (const name of READABLE) if (isText(given[name])) given[name] = translateTurkish(given[name]);
  // No children stays no children: an <input> must not get any.
  if ("children" in props) given.children = turkishChildren(props.children);
  return make(given);
}
