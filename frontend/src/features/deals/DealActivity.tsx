import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Timeline } from "@/features/timeline/Timeline";
import { getDealTimeline, getGetDealTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";
import { isApiError } from "@/shared/api/http";
import { addDealComment } from "@/shared/api/legacy";
import { Button, Kbd, Textarea, toast } from "@/shared/ui";
import { useRefreshDeals } from "./useRefreshDeals";

function CommentBox({ dealId }: { dealId: string }) {
  const refresh = useRefreshDeals();
  const [body, setBody] = useState("");
  const add = useMutation({
    mutationFn: () => addDealComment(dealId, body.trim()),
    onSuccess: () => {
      setBody("");
      toast.success("Note added");
      refresh(dealId);
    },
    // The draft stays, so nothing typed is lost.
    onError: (error) => toast.error(isApiError(error) ? error.message : "Note not saved"),
  });
  const submit = () => {
    if (body.trim() && !add.isPending) add.mutate();
  };
  return (
    <div className="mb-6 flex flex-col gap-2 rounded-lg border border-line p-2 focus-within:border-accent">
      <Textarea
        aria-label="Note"
        value={body}
        onChange={(event) => setBody(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
            event.preventDefault();
            submit();
          }
        }}
        placeholder="Add a note for the team: what happened, what's next…"
        className="min-h-16 border-0 px-1 shadow-none focus-visible:ring-0"
      />
      <div className="flex items-center justify-end gap-2">
        <span className="text-xs text-fg-subtle max-sm:hidden">
          <Kbd>⌘</Kbd> <Kbd>Enter</Kbd> to post
        </span>
        <Button size="sm" variant="primary" disabled={!body.trim()} loading={add.isPending} onClick={submit}>
          Add note
        </Button>
      </div>
    </div>
  );
}

/** Emails, calls with its stakeholders, meetings, stage moves and notes, newest first. */
export function DealActivity({ dealId, canComment }: { dealId: string; canComment: boolean }) {
  return (
    <div>
      {canComment ? <CommentBox dealId={dealId} /> : null}
      <Timeline
        queryKey={getGetDealTimelineQueryKey(dealId)}
        fetchPage={(cursor, kind, signal) => getDealTimeline(dealId, { ...(cursor ? { cursor } : {}), ...(kind.length ? { kind } : {}) }, { signal })}
        empty={{ title: "No activity yet", description: "Emails on the deal, calls with its stakeholders, meetings and notes show up here." }}
      />
    </div>
  );
}
