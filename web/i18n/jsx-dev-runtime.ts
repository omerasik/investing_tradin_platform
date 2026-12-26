import type { ElementType, Key } from "react";
import { jsx, jsxs } from "./jsx-runtime";

export { Fragment } from "./jsx-runtime";
export type { JSX } from "react/jsx-runtime";
export const jsxDEV = (type: ElementType, props: Record<string, unknown>, key: Key | undefined, isStatic: boolean) => (isStatic ? jsxs : jsx)(type, props, key);
