/** Several accounts in one search (Rakesh, 5 Nov): a comma, semicolon or new line separates them, as the server reads it. */
export const MAX_TERMS = 50;

export function termsOf(typed: string): string[] {
  const found = typed
    .split(/[,;\n\r]+/)
    .map((part) => part.trim().replace(/\s+/g, " "))
    .filter(Boolean);
  return [...new Set(found)].slice(0, MAX_TERMS);
}

/** What's left once one entry is taken out, written back the way it's shared in the link: q=LabVantage,Coupa. */
export function withoutTerm(typed: string, term: string): string {
  return termsOf(typed)
    .filter((other) => other !== term)
    .join(",");
}
