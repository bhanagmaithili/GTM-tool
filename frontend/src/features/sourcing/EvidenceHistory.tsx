import { useMemo } from "react";
import { Link } from "react-router-dom";

import type { SourcedAccountDetail } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { asRecord } from "./evidence";
import { Section } from "./EvidenceParts";
import { earlierVersions, latestDiff, type FieldChange } from "./researchDiff";
import { ReviewThread, StudioDeliveries } from "./ReviewThread";

interface PastDeal {
  name?: string;
  stage?: string;
  stage_entered?: string | null;
  owner?: string | null;
  last_activity?: string | null;
  lost_reason?: string | null;
  lost_reason_detail?: string | null;
  notes?: string | null;
  stages?: { stage?: string; date?: string | null; reason?: string | null }[];
}
interface PastStageNote {
  to_stage?: string;
  date?: string;
  reason_category?: string;
  note?: string | null;
  reengage_trigger?: string | null;
}
interface PastSourcing {
  motion?: string;
  status?: string;
  ignore_reason?: string | null;
  review_after?: string | null;
}

function humanKey(key: string): string {
  const spaced = key.replace(/\./g, " · ").replace(/_/g, " ").replace(/\b(icp|ps|si|hq|id|url)\b/g, (word) => word.toUpperCase()).replace(/\bsor\b/g, "SoR");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

/** Past deals and decisions on a returning account, what Studio made of them, and what's different now. */
export function PastContextBlock({ account, research }: { account: SourcedAccountDetail; research: Record<string, unknown> }) {
  const context = asRecord(account.past_context) as { deals?: PastDeal[]; sourcing?: PastSourcing[]; stage_notes?: PastStageNote[] };
  const summary = research.past_context_summary ? String(research.past_context_summary) : null;
  const changed = research.what_changed ? String(research.what_changed) : null;
  if (!summary && !changed && !context.deals?.length && !context.sourcing?.length && !context.stage_notes?.length) return null;
  return (
    <Section title="Past context">
      <div className="flex flex-col gap-2 text-sm">
        {summary ? <p className="break-words">{summary}</p> : null}
        {changed ? <p className="break-words">What changed: {changed}</p> : null}
        {(context.deals ?? []).map((deal, index) => (
          <div key={index} className="min-w-0 break-words">
            <p className="font-medium text-fg">
              {deal.name}: {deal.stage}
              {deal.stage_entered ? ` since ${deal.stage_entered}` : ""}
            </p>
            <p className="text-xs text-fg-muted">
              {[deal.owner ? `Owner ${deal.owner}` : null, deal.last_activity ? `Last activity ${deal.last_activity}` : null, deal.lost_reason ? `Reason: ${humanKey(deal.lost_reason)}` : null].filter(Boolean).join(" · ")}
            </p>
            {deal.lost_reason_detail ? <p className="text-xs text-fg-muted">{deal.lost_reason_detail}</p> : null}
            {deal.notes ? <p className="text-xs text-fg-muted">{deal.notes}</p> : null}
            {deal.stages?.length ? <p className="text-xs text-fg-subtle">{deal.stages.map((stage) => `${stage.stage} ${stage.date ?? ""}`.trim()).join(" → ")}</p> : null}
          </div>
        ))}
        {(context.stage_notes ?? []).map((note, index) => (
          <div key={index} className="min-w-0 text-xs break-words text-fg-muted">
            <p>
              {[note.date, note.to_stage ? humanKey(note.to_stage) : null, note.reason_category ? humanKey(note.reason_category) : null].filter(Boolean).join(" · ")}
            </p>
            {note.note ? <p className="text-fg">{note.note}</p> : null}
            {note.reengage_trigger ? <p>Worth re-engaging if: {note.reengage_trigger}</p> : null}
          </div>
        ))}
        {(context.sourcing ?? []).map((decision, index) => (
          <p key={index} className="text-xs text-fg-muted">
            Sourcing ({decision.motion}): {decision.status ? humanKey(decision.status) : "unknown"}
            {decision.ignore_reason ? `, ${humanKey(decision.ignore_reason)}` : ""}
            {decision.review_after ? `, review after ${decision.review_after}` : ""}
          </p>
        ))}
      </div>
    </Section>
  );
}

function FieldChanges({ changes }: { changes: FieldChange[] }) {
  return (
    <dl className="flex flex-col gap-1.5 text-sm">
      {changes.map((field) => (
        <div key={field.key} className="min-w-0 break-words">
          <dt className="text-xs text-fg-muted">{humanKey(field.key)}</dt>
          <dd>
            {field.before ? <del className="text-fg-muted">{field.before}</del> : null} {field.after ? <ins className="no-underline">{field.after}</ins> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** The thread, what changed between rounds, and where the account has been. */
export function ReviewHistory({ account }: { account: SourcedAccountDetail }) {
  const diff = useMemo(() => latestDiff(account.research, account.research_history), [account]);
  const earlier = useMemo(() => earlierVersions(account.research_history).filter((version) => version.changes.length), [account]);
  const changes = (account.research.changes ?? []) as unknown[];
  // One note from its own motion only repeats the reason at the top.
  const allNotes = (account.routing_notes ?? []) as { motion?: string; reason?: string | null; routed_from?: string | null }[];
  const notes = allNotes.length > 1 || allNotes.some((note) => note.routed_from) ? allNotes : [];
  const hasAny = changes.length || diff.length || account.thread.length || account.deliveries.length || account.review_loop_error || account.research_history.length || notes.length || account.possible_duplicate || account.company_id;
  if (!hasAny) return null;
  return (
    <Section title="Review history">
      <div className="flex flex-col gap-3">
        {account.possible_duplicate ? (
          <p className="text-sm">
            Possible duplicate of{" "}
            {account.duplicate_of_id ? (
              <Link to={`/accounts/${account.duplicate_of_id}`} className="text-accent hover:underline">
                {account.duplicate_of_name ?? "an account in the CRM"}
              </Link>
            ) : (
              (account.duplicate_of_name ?? "a record in the CRM")
            )}
          </p>
        ) : account.company_id ? (
          <Link to={`/accounts/${account.company_id}`} className="text-sm text-accent hover:underline">
            Open the account in the CRM
          </Link>
        ) : null}
        {changes.length || diff.length ? (
          <div>
            <p className="mb-1 text-xs font-medium text-fg">What changed in round {account.review_round}</p>
            {changes.length ? (
              <ul className="mb-2 list-disc pl-4 text-sm">
                {changes.map((change, index) => (
                  <li key={index} className="break-words">
                    {typeof change === "string" ? change : JSON.stringify(change)}
                  </li>
                ))}
              </ul>
            ) : null}
            <FieldChanges changes={diff} />
          </div>
        ) : null}
        {account.thread.length ? (
          <div>
            <p className="mb-1 text-xs font-medium text-fg">Comments</p>
            <ReviewThread comments={account.thread} />
          </div>
        ) : null}
        {account.deliveries.length || account.review_loop_error ? (
          <div>
            <p className="mb-1 text-xs font-medium text-fg">Studio</p>
            <StudioDeliveries deliveries={account.deliveries} />
            {account.review_loop_error ? <p className="mt-1 text-xs break-words text-danger">{account.review_loop_error}</p> : null}
          </div>
        ) : null}
        {notes.length ? (
          <div>
            <p className="mb-1 text-xs font-medium text-fg">Routing</p>
            <ul className="flex flex-col gap-1 text-sm">
              {notes.map((note, index) => (
                <li key={index} className="break-words">
                  {note.motion}
                  {note.routed_from ? ` (routed from ${note.routed_from})` : ""}
                  {note.reason ? `: ${note.reason}` : ""}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {account.research_history.length ? <p className="text-xs text-fg-muted">{account.research_history.length} earlier {account.research_history.length === 1 ? "version" : "versions"} kept with this account.</p> : null}
        {earlier.map((version, index) => (
          <details key={index} className="text-sm">
            <summary className="cursor-pointer text-xs font-medium text-fg">
              {version.round !== null ? `What changed in round ${version.round}` : "An earlier change"}
              {version.at ? ` · ${formatDay(version.at)}` : ""}
            </summary>
            <div className="mt-1.5">
              <FieldChanges changes={version.changes} />
            </div>
          </details>
        ))}
      </div>
    </Section>
  );
}
