const EMAIL = /^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$/;

/** Addresses typed or pasted in any shape (commas, semicolons, spaces, new lines), lower-cased and de-duplicated, with the ones that aren't addresses set apart. */
export function parseEmails(text: string): { emails: string[]; invalid: string[] } {
  const parts = text
    .split(/[\s,;]+/)
    .map((part) => part.trim().toLowerCase())
    .filter(Boolean);
  const emails = [...new Set(parts.filter((part) => EMAIL.test(part)))];
  const invalid = [...new Set(parts.filter((part) => !EMAIL.test(part)))];
  return { emails, invalid };
}

/** Whether a number lands on the step (whole numbers by default, 0.5 for half hours). */
export function onStep(n: number, step = 1): boolean {
  return Math.abs(n / step - Math.round(n / step)) < 1e-9;
}

/** A number kept within its allowed range, on the nearest step (whole numbers by default); blank or nonsense falls back. */
export function clamp(value: unknown, min: number, max: number, fallback: number, step = 1): number {
  const places = (String(step).split(".")[1] ?? "").length;
  const n = Number((Math.round(Number(value) / step) * step).toFixed(places));
  return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : fallback;
}
