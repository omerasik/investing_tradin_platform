"use client";

import { useEffect, useState } from "react";
import type { CalculationAnswer } from "./calculation-answer";

const DEBOUNCE_MS = 350;

/**
 * Sends ``request`` (JSON text) once the typing pauses and ``complete`` holds. The answer is returned only while the
 * request is still the one it was calculated from. ``read`` must be a constant of its module.
 */
export function useCalculation<T>(url: string, request: string, complete: boolean, read: (status: number, body: unknown) => CalculationAnswer<T>) {
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<T> } | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!complete) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      let answer: CalculationAnswer<T>;
      try {
        const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: request, signal: controller.signal });
        answer = read(response.status, await response.json().catch(() => null));
      } catch {
        if (controller.signal.aborted) return;
        answer = { kind: "FAILED", message: "The calculation service did not answer." };
      }
      if (!controller.signal.aborted) setAnswered({ request, answer });
    }, DEBOUNCE_MS);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [url, request, complete, attempt, read]);
  return { answer: complete && answered?.request === request ? answered.answer : null, again: () => setAttempt((n) => n + 1) };
}
