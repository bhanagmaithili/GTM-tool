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

/** A number kept within its allowed range; blank or nonsense falls back. */
export function clamp(value: unknown, min: number, max: number, fallback: number): number {
  const n = Math.round(Number(value));
  return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : fallback;
}
