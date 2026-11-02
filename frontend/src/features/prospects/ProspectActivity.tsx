import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Timeline, type TimelineKind } from "@/features/timeline/Timeline";
import { getGetProspectTimelineQueryKey, getProspectTimeline } from "@/shared/api/generated/timeline/timeline";
import { isApiError } from "@/shared/api/http";
import { addProspectComment } from "@/shared/api/legacy";
import { Button, Kbd, Textarea, toast } from "@/shared/ui";
import { useRefreshProspects } from "./useRefreshProspects";

/** A comment for the team, kept on the prospect's timeline. */
function CommentBox({ prospectId }: { prospectId: string }) {
  const refresh = useRefreshProspects();
  const [body, setBody] = useState("");
  const add = useMutation({
    mutationFn: () => addProspectComment(prospectId, body.trim()),
    onSuccess: () => {
      setBody("");
      toast.success("Comment added");
      refresh(prospectId);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't add the comment"),
  });
  const submit = () => {
    if (body.trim() && !add.isPending) add.mutate();
  };

  return (
    <div className="mb-6 flex flex-col gap-2 rounded-lg border border-line p-2 focus-within:border-accent">
      <Textarea
        aria-label="Comment"
        value={body}
        onChange={(event) => setBody(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
            event.preventDefault();
            submit();
          }
        }}
        placeholder="Add a comment: what happened, what's next…"
        className="min-h-16 border-0 px-1 shadow-none focus-visible:ring-0"
      />
      <div className="flex items-center justify-end gap-2">
        <span className="text-xs text-fg-subtle max-sm:hidden">
          <Kbd>⌘</Kbd> <Kbd>Enter</Kbd> to post
        </span>
        <Button size="sm" variant="primary" disabled={!body.trim()} loading={add.isPending} onClick={submit}>
          Comment
        </Button>
      </div>
    </div>
  );
}

/** Every touch on this prospect, newest first, with a box to add a comment. */
export function ProspectActivity({ prospectId, canComment, initialKinds }: { prospectId: string; canComment: boolean; initialKinds?: TimelineKind[] }) {
  return (
    <div>
      {canComment ? <CommentBox prospectId={prospectId} /> : null}
      <Timeline
        queryKey={getGetProspectTimelineQueryKey(prospectId)}
        fetchPage={(cursor, kind, signal) => getProspectTimeline(prospectId, { ...(cursor ? { cursor } : {}), ...(kind.length ? { kind } : {}) }, { signal })}
        empty={{ title: "No activity yet", description: "Calls, emails, LinkedIn touches and comments with this prospect show up here." }}
        showProspect={false}
        initialKinds={initialKinds}
      />
    </div>
  );
}
