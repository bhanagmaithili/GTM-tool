/** The ONE wording of the Checker on every screen (the same sentences as gtm/modules/content/checker_words.py, tested on the same cases):
 * "Checker: 3 of 11 checks failed", "Checker: 1 of 11 checks flagged", "Checker: all 11 passed", "Checker: not run yet". The count is the Checker's own per-check answer. */
export const NOT_RUN = "Checker: not run yet";

export interface CheckResultRow {
  result?: string | null;
}

export function checkerLine(verdict: string | null | undefined, rows: readonly CheckResultRow[] = []): string {
  if (verdict !== "pass" && verdict !== "flag" && verdict !== "fail") return NOT_RUN;
  const total = rows.length;
  const count = (result: string) => rows.filter((row) => row.result === result).length;
  if (verdict === "pass") return total ? `Checker: all ${total} passed` : "Checker: passed";
  const bad = count(verdict === "fail" ? "fail" : "warn");
  const word = verdict === "fail" ? "failed" : "flagged";
  return total && bad ? `Checker: ${bad} of ${total} check${total === 1 ? "" : "s"} ${word}` : `Checker: ${word}`;
}
