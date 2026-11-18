import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { utc } from "./utcTime";
import { Tag, type TagColor } from "@/shared/ui";

import { CheckerRows, type CheckRowView } from "./CheckerRows";
import { RecheckBar, type RecheckExtras } from "./RecheckBar";

/** The fields the Checker verdict adds to a piece (gtm/modules/content/schemas.py); not in the generated type until it is regenerated. */
export interface CheckerExtras {
  check_verdict?: "pass" | "flag" | "fail" | null;
  check_issues?: { rule: string; excerpt: string; severity: string; fix?: string; location?: string }[];
  check_summary?: string | null;
  check_at?: string | null;
  check_rows?: CheckRowView[];
}

export const CHECK_VERDICT: Record<string, { label: string; color: TagColor; text: string }> = {
  pass: { label: "Checker: pass", color: "green", text: "The Checker found nothing to flag." },
  flag: { label: "Checker: flag", color: "amber", text: "The Checker flagged something. Read it before you approve." },
  fail: { label: "Checker: fail", color: "red", text: "The Checker says this draft fails. Read why before you approve." },
};

/** What the pipeline's Checker said about the draft. It shows what was found and blocks nothing: approving stays a person's call. A fail is in red, placed above the Approve button. */
export function CheckerPanel({ piece }: { piece: ContentPieceDetail }) {
  const { check_verdict: verdict, check_issues: issues = [], check_summary: summary, check_at: at, check_rows: rows = [] } = piece as ContentPieceDetail & CheckerExtras;
  const again = piece as ContentPieceDetail & RecheckExtras;
  if (!verdict && issues.length === 0 && rows.length === 0 && !again.can_recheck && !again.rechecking && !again.recheck_note) return null;
  const state = verdict ? CHECK_VERDICT[verdict] : null;
  const failed = verdict === "fail";
  return (
    <section aria-label="Checker" className={`flex flex-col gap-2 rounded-lg border p-3 ${failed ? "border-danger" : "border-line"}`}>
      <h3 className="flex flex-wrap items-center gap-2 text-sm font-medium">
        Checker {state ? <Tag color={state.color}>{state.label}</Tag> : <Tag color="gray">No verdict</Tag>}
        {at ? <span className="text-xs font-normal text-fg-muted">{formatDateTime(utc(at))}</span> : null}
      </h3>
      <RecheckBar piece={piece} />
      {summary ? <p className="text-sm">{summary}</p> : null}
      <p role={failed ? "alert" : undefined} className={`text-sm ${failed ? "text-danger" : "text-fg-muted"}`}>
        {state?.text ?? "The Checker answered without a pass, flag or fail."}
      </p>
      {rows.length > 0 ? (
        <CheckerRows rows={rows} />
      ) : issues.length > 0 ? (
        <ul className="flex flex-col gap-2">
          {issues.map((issue, index) => (
            <li key={index} className="text-sm">
              <span className="font-medium">{issue.rule || "Issue"}</span>
              {issue.severity ? <span className="text-fg-muted"> · {issue.severity}</span> : null}
              {issue.location ? <span className="text-fg-muted"> · {issue.location}</span> : null}
              {issue.fix ? <p className="mt-0.5 text-fg-muted">Fix: {issue.fix}</p> : null}
              {issue.excerpt ? <p className="mt-0.5 whitespace-pre-wrap text-fg-muted">&ldquo;{issue.excerpt}&rdquo;</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

/** A small tag for the piece list: only for a flag or a fail. */
export function CheckerTag({ piece }: { piece: object }) {
  const verdict = (piece as CheckerExtras).check_verdict;
  if (verdict !== "flag" && verdict !== "fail") return null;
  return <Tag color={CHECK_VERDICT[verdict].color}>{CHECK_VERDICT[verdict].label}</Tag>;
}
