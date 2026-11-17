import { useState } from "react";

import { useGetEventAccountReview } from "@/shared/api/generated/event-accounts/event-accounts";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";

import { GROUPS, GROUP_LABEL, GROUP_TONE } from "./labels";

const EVIDENCE_LABEL: Record<string, string> = { named_person: "Named person", designation: "Job title only", company_only: "Company only" };
import { BulkApprove } from "./BulkApprove";
import { groupCounts } from "./format";
import { ReviewDrawer } from "./ReviewDrawer";

/**
 * The companies that wait for an approver (state "pending") or were ignored, grouped like the list with a count per group. Each row opens a drawer with the reasons and the
 * company's own activity. People who can't approve (Marketing, for one) read the queue and see that it waits for an approver; they get no buttons.
 */
export function ReviewQueue({ eventId, state }: { eventId: string; state: "pending" | "ignored" }) {
  const [open, setOpen] = useState<string | null>(null);
  const { data, isLoading, isError } = useGetEventAccountReview(eventId, { state });
  if (isLoading) return <Skeleton className="h-40" />;
  if (isError || !data) return <ErrorState title="Couldn't load the review queue" />;
  const groups = GROUPS.filter((key) => data.by_group[key]);
  return (
    <div className="flex flex-col gap-3" data-tour={state === "pending" ? "event-review-queue" : "event-review-ignored"}>
      {state === "pending" ? (
        <p className="text-sm text-fg-muted">
          {data.can_approve ? "Imported companies join the event's list only when you approve them." : "Waiting for review by an approver. You can read the reasons for each company; only an approver adds or ignores them."}
        </p>
      ) : null}
      {data.items.length === 0 ? (
        <EmptyState title={state === "pending" ? "Nothing waiting for review" : "Nothing ignored yet"} description={state === "pending" ? "Companies you import wait here until an approver adds them to the event." : "Accounts you ignore, with your comment, appear here."} />
      ) : (
        groups.map((key) => {
          const counts = state === "pending" ? data.groups?.find((g) => g.group === key) : undefined;
          return (
          <section key={key} className="flex flex-col gap-1" data-tour={`event-review-group-${key}`}>
            <h3 className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium text-fg">
              <Badge tone={GROUP_TONE[key]}>{GROUP_LABEL[key]}</Badge>
              <span className="text-fg-muted" data-tour={`event-review-counts-${key}`}>
                {counts ? groupCounts(counts) : data.by_group[key]}
              </span>
              {counts && state === "pending" ? (
                data.can_approve ? <BulkApprove eventId={eventId} group={counts} /> : <span className="text-xs font-normal text-fg-muted">Waiting for review by an approver</span>
              ) : null}
            </h3>
            <ul className="divide-y divide-line rounded-md border border-line">
              {data.items
                .filter((item) => item.group === key)
                .map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2 text-sm">
                    <div className="min-w-[12rem] flex-1">
                      <div className="font-medium break-words text-fg">{item.name}</div>
                      <div className="text-xs break-words text-fg-muted">{item.domain}</div>
                      {item.source === "fit_research" ? (
                        <div className="mt-1 flex min-w-0 flex-wrap items-center gap-1 text-xs text-fg-muted" data-testid="fit-research">
                          <Badge tone="info">From fit research</Badge>
                          {item.research?.evidence ? <Badge tone="neutral">{EVIDENCE_LABEL[item.research.evidence] ?? item.research.evidence}</Badge> : null}
                          {item.research?.icp_verdict ? <span>ICP: {item.research.icp_verdict}</span> : null}
                          {item.research?.persona_match ? <span>Persona: {item.research.persona_match}</span> : null}
                          {item.research?.edition ? <span>{item.research.edition}</span> : null}
                          {item.research?.source_url && /^https?:\/\//i.test(item.research.source_url) ? <a href={item.research.source_url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">Source</a> : null}
                          {item.research?.titles?.length ? <span className="min-w-0 break-words">{item.research.titles.join(", ")}</span> : null}
                        </div>
                      ) : null}
                      {!item.matched ? <Badge tone="warning" className="mt-1">Link the account first</Badge> : null}
                      {state === "ignored" ? (
                        <div className="text-xs text-fg-muted">
                          {item.review_comment} · {item.reviewed_by?.name ?? "someone"}, {formatDay(item.reviewed_at)}
                        </div>
                      ) : null}
                    </div>
                    <Button variant="ghost" onClick={() => setOpen(item.id)} aria-label={`Review ${item.name}`} data-tour={`event-review-row-${item.id}`}>
                      {state === "ignored" ? "Open" : "Review"}
                    </Button>
                  </li>
                ))}
            </ul>
          </section>
          );
        })
      )}
      {open ? <ReviewDrawer eventId={eventId} rowId={open} canApprove={data.can_approve} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
