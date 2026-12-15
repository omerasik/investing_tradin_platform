import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Join class names; later Tailwind utilities override earlier ones (so callers can extend a component). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
