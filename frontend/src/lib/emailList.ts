/**
 * Parse a typed recipient list ("a@x.com, b@y.com" — commas, semicolons,
 * spaces or new lines) into unique addresses plus the entries that aren't
 * valid emails. Settings keeps the raw text while you type and only parses on
 * save, so separators aren't swallowed mid-edit.
 */
const EMAIL = /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/;

export function parseEmailList(raw: string): { emails: string[]; invalid: string[] } {
  const emails: string[] = [];
  const invalid: string[] = [];
  const seen = new Set<string>();
  for (const token of raw.split(/[\s,;]+/)) {
    const value = token.trim();
    if (!value) continue;
    if (!EMAIL.test(value)) {
      invalid.push(value);
      continue;
    }
    const key = value.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    emails.push(value);
  }
  return { emails, invalid };
}
