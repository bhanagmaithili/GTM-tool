import { useState } from "react";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, isApiError } from "@/shared/api/http";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Button, Input, Skeleton, toast } from "@/shared/ui";

const BASE = "/api/v2/events";
const WORDS = { repeat: "Repeat", drop: "Drop", change: "Change" } as const;
type Decision = keyof typeof WORDS;

interface PostReview {
  status: "none" | "scheduled" | "asked" | "not_asked";
  due_on?: string | null;
  asked_at?: string | null;
  reviewers?: { id: string; name: string }[];
  draft?: { summary?: string; what_worked?: string[]; what_didnt?: string[]; recommendation?: Decision | null; reasons?: string[]; next_year_notes?: string } | null;
  decision?: Decision | null;
  decision_note?: string | null;
  decided_by?: { name: string } | null;
  decided_at?: string | null;
  can_decide?: boolean;
}

export function usePostReview(eventId: string) {
  return useQuery({ queryKey: [BASE, eventId, "post-review"], queryFn: () => apiFetch<PostReview>(`${BASE}/${eventId}/post-review`) });
}

/** The post-event review (E49-1): when it is due, the agent's draft, and the repeat, drop or change decision saved on the event. Nothing here sends anything. */
export function PostReviewPanel({ eventId }: { eventId: string }) {
  const query = usePostReview(eventId);
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const decide = useMutation({
    mutationFn: (decision: Decision) => apiFetch<PostReview>(`${BASE}/${eventId}/post-review/decision`, { method: "PUT", body: JSON.stringify({ decision, note: note.trim() || null }) }),
    onSuccess: () => { setNote(""); return queryClient.invalidateQueries({ queryKey: [BASE, eventId, "post-review"] }); },
    onError: (problem) => toast.error(isApiError(problem) ? problem.message : "That didn't save."),
  });
  if (query.isLoading) return <Skeleton className="h-24" />;
  const data = query.data;
  if (!data || data.status === "none") return <p className="text-sm text-fg-muted" data-tour="event-post-review">The review is scheduled when the event is marked Done, and asked for five days later.</p>;
  const draft = data.draft;
  return (
    <div className="flex min-w-0 flex-col gap-3" data-tour="event-post-review">
      <p className="text-sm text-fg-muted">
        {data.status === "scheduled" ? `Due ${data.due_on}. It is asked for that day while the events review agent is on.` : data.status === "asked" && !draft ? `Asked ${data.asked_at ? formatDateTime(data.asked_at) : ""}. The draft shows here when it is ready.` : "A draft to read: it changes nothing and sends nothing."}
        {data.reviewers?.length ? ` Readers: ${data.reviewers.map((p) => p.name).join(", ")}.` : ""}
      </p>
      {draft?.summary ? (
        <div className="flex min-w-0 flex-col gap-2" data-testid="post-review-draft">
          {draft.recommendation ? <Badge>{`Suggests: ${WORDS[draft.recommendation]}`}</Badge> : null}
          <p className="min-w-0 break-words whitespace-pre-line text-sm">{draft.summary}</p>
          {(draft.what_worked ?? []).length ? <ul className="list-disc pl-5 text-sm">{(draft.what_worked ?? []).map((t, i) => <li key={`w${i}`}>{t}</li>)}</ul> : null}
          {(draft.what_didnt ?? []).length ? <ul className="list-disc pl-5 text-sm">{(draft.what_didnt ?? []).map((t, i) => <li key={`d${i}`}>{t}</li>)}</ul> : null}
        </div>
      ) : null}
      {data.decision ? <p className="text-sm" data-testid="post-review-decision">{`Decision: ${WORDS[data.decision]}${data.decision_note ? `. ${data.decision_note}` : ""} (${data.decided_by?.name ?? "someone"}, ${data.decided_at ? formatDateTime(data.decided_at) : ""})`}</p> : null}
      {data.can_decide ? (
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label="Why" placeholder="Why, in a few words" className="w-64" value={note} onChange={(e) => setNote(e.target.value)} />
          {(Object.keys(WORDS) as Decision[]).map((d) => <Button key={d} size="sm" variant={d === data.decision ? "primary" : "secondary"} disabled={decide.isPending} onClick={() => decide.mutate(d)}>{WORDS[d]}</Button>)}
        </div>
      ) : null}
    </div>
  );
}
