import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetFeedbackActivityQueryKey, getGetFeedbackQueryKey, useCommentOnFeedback, useGetFeedbackActivity } from "@/shared/api/generated/feedback/feedback";
import type { FeedbackActivityItem, FeedbackItem, FeedbackSummary } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { STAGE } from "./statuses";

function Entry({ entry, now }: { entry: FeedbackActivityItem; now: Date }) {
  const when = (
    <span className="text-xs text-fg-subtle" title={formatDateTime(entry.created_at)}>
      {formatRelative(entry.created_at, now)}
    </span>
  );
  if (entry.kind !== "comment") {
    const said = entry.body ?? "";
    const what = entry.kind === "stage" && entry.to_stage ? `moved this to ${STAGE[entry.to_stage].label}` : said.charAt(0).toLowerCase() + said.slice(1);
    return (
      <li className="text-xs text-fg-muted">
        {entry.actor ?? "Someone"} {what} · {when}
      </li>
    );
  }
  return (
    <li className="flex flex-col gap-0.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-medium text-fg">{entry.actor ?? "Someone"}</span>
        {when}
        {entry.steers ? <Tag color="blue">Steers the work</Tag> : null}
      </div>
      <p className="whitespace-pre-wrap break-words text-sm text-fg">{entry.body}</p>
    </li>
  );
}

/** Comments and what's happened, opened on demand. Whose comment steers the work is decided on the server when it's written. */
export function TaskActivity({ item, access, now }: { item: FeedbackItem; access: FeedbackSummary; now: Date }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [body, setBody] = useState("");
  const activity = useGetFeedbackActivity(item.id, { query: { enabled: open } });
  const comment = useCommentOnFeedback({
    mutation: {
      onSuccess: () => {
        setBody("");
        return Promise.all([queryClient.invalidateQueries({ queryKey: getGetFeedbackActivityQueryKey(item.id) }), queryClient.invalidateQueries({ queryKey: getGetFeedbackQueryKey() })]);
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
    },
  });
  const hint = access.can_approve ? "Your comment steers the work." : access.can_review && !item.approved_at ? "Your comment steers the work until it's approved." : "This is a note. It doesn't change the work.";
  return (
    <div className="flex flex-col gap-2">
      <button type="button" aria-expanded={open} className="self-start rounded-sm text-xs font-medium text-fg-muted hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => setOpen(!open)}>
        {open ? "Hide comments and history" : item.comments ? `Comments (${item.comments}) and history` : "Comment, or see the history"}
      </button>
      {open ? (
        <div className="flex flex-col gap-3 rounded-md bg-surface-raised p-3">
          {activity.isLoading ? <Skeleton className="h-10" /> : null}
          {activity.data?.length ? (
            <ul className="flex flex-col gap-2">
              {activity.data.map((entry) => (
                <Entry key={entry.id} entry={entry} now={now} />
              ))}
            </ul>
          ) : null}
          <div className="flex flex-col gap-1.5">
            <Textarea aria-label="Add a comment" rows={2} maxLength={5000} className="min-h-14" value={body} placeholder="A better way to fix it, or anything to add" onChange={(event) => setBody(event.target.value)} />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-fg-subtle">{hint}</span>
              <Button size="sm" disabled={!body.trim() || comment.isPending} onClick={() => comment.mutate({ feedbackId: item.id, data: { body } })}>
                Comment
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
