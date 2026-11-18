import type { CheckRowView } from "./CheckerRows";

/** The quotes the Checker flagged, for the draft preview to mark (and for anything else that wants them). */
export function checkHighlights(piece: object): string[] {
  const { check_rows: rows = [], check_issues: issues = [] } = piece as { check_rows?: CheckRowView[]; check_issues?: { excerpt?: string }[] };
  const quotes = [...rows.flatMap((row) => row.flags.map((flag) => flag.evidence)), ...issues.map((issue) => issue.excerpt ?? "")];
  return [...new Set(quotes.map((quote) => quote.trim()).filter(Boolean))];
}
