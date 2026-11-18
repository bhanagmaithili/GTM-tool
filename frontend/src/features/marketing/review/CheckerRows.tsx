import { Tag, type TagColor } from "@/shared/ui";

/** One check of the Checker's answer (gtm/modules/content/check_rows.py); not in the generated type until it is regenerated. */
export interface CheckRowView {
  id: string;
  name: string;
  /** One line on what the check verifies (the CRM's catalog); empty when unknown. Optional until the generated type is regenerated. */
  meaning?: string;
  result: "pass" | "warn" | "fail" | "";
  flags: { issue: string; fix: string; evidence: string; location: string }[];
}

const RESULT: Record<string, { label: string; color: TagColor }> = {
  fail: { label: "Fail", color: "red" },
  warn: { label: "Warning", color: "amber" },
};

/** The quoted text with the flagged words marked, so the eye lands on them. */
function Quote({ text }: { text: string }) {
  return (
    <blockquote className="mt-1 whitespace-pre-wrap border-l-2 border-line pl-2 text-fg-muted">
      <mark className="rounded bg-amber-100 px-0.5 text-fg dark:bg-amber-900/40">{text}</mark>
    </blockquote>
  );
}

const heading = (row: CheckRowView) => (row.name ? `${row.id} · ${row.name}` : row.id || "Check");

/** What the Checker found, one row per check that failed or warned, and every check that passed listed with what it verified behind "N checks passed". Display only. */
export function CheckerRows({ rows }: { rows: CheckRowView[] }) {
  const problems = rows.filter((row) => row.result === "fail" || row.result === "warn").sort((a, b) => Number(b.result === "fail") - Number(a.result === "fail"));
  const passed = rows.filter((row) => row.result === "pass");
  return (
    <div className="flex flex-col gap-3">
      {problems.length > 0 ? (
        <ul aria-label="Checks to look at" className="flex flex-col gap-3">
          {problems.map((row) => (
            <li key={row.id + row.name} className="flex flex-col gap-1 text-sm">
              <span className="flex flex-wrap items-center gap-2 font-medium">
                {heading(row)} <Tag color={RESULT[row.result].color}>{RESULT[row.result].label}</Tag>
              </span>
              {row.flags.map((flag, index) => (
                <div key={index} className="flex flex-col gap-0.5 pl-1">
                  {flag.location ? <span className="text-xs text-fg-muted">Where: {flag.location}</span> : null}
                  {flag.issue ? <p>{flag.issue}</p> : null}
                  {flag.evidence ? <Quote text={flag.evidence} /> : null}
                  {flag.fix ? <p className="text-fg-muted">Fix: {flag.fix}</p> : null}
                </div>
              ))}
            </li>
          ))}
        </ul>
      ) : null}
      {passed.length > 0 ? (
        <details className="text-sm text-fg-muted">
          <summary className="cursor-pointer">{passed.length === 1 ? "1 check passed" : `${passed.length} checks passed`}</summary>
          <ul aria-label="Checks that passed" className="mt-1 flex flex-col gap-1">
            {passed.map((row) => (
              <li key={row.id + row.name} className="flex items-start gap-2">
                <span aria-hidden="true" className="text-green-600 dark:text-green-400">✓</span>
                <span>
                  <span className="font-medium text-fg">{heading(row)}</span>
                  {row.meaning ? <span>{`: ${row.meaning}`}</span> : null}
                </span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}
