/** What a calculation route answered, as a page shows it. Shared by the calculators that send typed text and show the result. */
export type Reason = { code: string; field: string | null; message: string };
export type CalculationAnswer<T> = { kind: "VALUE"; value: T } | { kind: "REFUSED"; reasons: Reason[] } | { kind: "FAILED"; message: string };
export type Checked<T> = { ok: true; value: T } | { ok: false; reason: string };

export const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** Turn one HTTP answer into a value, named refusals or a plain failure. ``validate`` refuses a body that breaks its contract. */
export function readCalculationAnswer<T>(status: number, body: unknown, refusedCode: string, validate: (body: unknown) => Checked<T>): CalculationAnswer<T> {
  if (status === 200) {
    const checked = validate(body);
    return checked.ok ? { kind: "VALUE", value: checked.value } : { kind: "FAILED", message: `The answer was not readable (${checked.reason}). No result is shown.` };
  }
  const detail = isObj(body) ? body.detail : undefined;
  if (status === 422 && isObj(detail) && detail.code === refusedCode && Array.isArray(detail.reasons) && detail.reasons.length > 0
    && detail.reasons.every((r) => isObj(r) && typeof r.code === "string" && typeof r.message === "string" && (r.field === null || typeof r.field === "string")))
    return { kind: "REFUSED", reasons: detail.reasons as Reason[] };
  if (status === 401 || status === 403) return { kind: "FAILED", message: "You are not signed in, or your role may not use the calculator." };
  if (status === 429) return { kind: "FAILED", message: "Too many requests in one minute. Wait a moment, then calculate again." };
  if (status === 422) return { kind: "FAILED", message: "The request was not accepted. Check the numbers you entered." };
  return { kind: "FAILED", message: "The calculation service did not answer." };
}
