import { Play } from "lucide-react";
import { useState } from "react";

import { getReviewCommentAudio } from "@/shared/api/generated/sourcing/sourcing";
import type { GateDelivery, ReviewComment } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Badge, Button, toast, type BadgeTone } from "@/shared/ui";
import { isResearchRequest } from "./evidence";
import { Section } from "./EvidenceParts";
import { LinkedText } from "./LinkedText";

/** Recordings need the session, so they're fetched when asked for rather than linked. */
function Playback({ commentId }: { commentId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  if (url) return <audio controls src={url} className="mt-1 h-8 w-full max-w-72" />;
  const load = async () => {
    setLoading(true);
    try {
      setUrl(URL.createObjectURL(await getReviewCommentAudio(commentId)));
    } catch {
      toast.error("That recording didn't load");
    } finally {
      setLoading(false);
    }
  };
  return (
    <Button size="sm" variant="ghost" className="-ml-2" disabled={loading} onClick={load}>
      <Play aria-hidden className="size-3.5" /> Play recording
    </Button>
  );
}

function words(comment: ReviewComment) {
  if (comment.transcript_status === "pending") return <p className="text-fg-muted italic">Writing out the recording…</p>;
  if (comment.transcript_status === "failed") return <p className="text-danger">{comment.transcript_error ?? "The recording couldn't be written out."}</p>;
  return <LinkedText text={comment.text ?? ""} className="block break-words whitespace-pre-wrap text-fg" />;
}

/** Every comment on the account, oldest first, with its recording where it was spoken. */
export function ReviewThread({ comments }: { comments: ReviewComment[] }) {
  return (
    <ul className="flex flex-col gap-3 text-sm">
      {comments.map((comment) => (
        <li key={comment.id} className="min-w-0">
          <p className="text-xs text-fg-muted">
            {comment.author?.name ?? "Someone"} · {formatRelative(comment.created_at)} · Round {comment.round}
            {comment.purpose === "note" ? " · Note" : ""}
          </p>
          {words(comment)}
          {comment.has_audio ? <Playback commentId={comment.id} /> : null}
        </li>
      ))}
    </ul>
  );
}

/** What people said about the account, first thing under the row, with any research asked for by button as one quiet line. */
export function AccountComments({ comments }: { comments: ReviewComment[] }) {
  const said = comments.filter((comment) => !isResearchRequest(comment));
  const asked = comments.filter(isResearchRequest);
  const last = asked[asked.length - 1];
  const request = last ? (
    <p className="text-xs text-fg-muted">
      Research requested {asked.length > 1 ? `${asked.length} times, last ` : ""}by {last.author?.name ?? "someone"} · {formatRelative(last.created_at)}
    </p>
  ) : null;
  if (!said.length) return request ? <div className="min-w-0 border-t border-line-subtle px-4 py-2.5 md:px-6">{request}</div> : null;
  return (
    <Section title={said.length === 1 ? "1 comment" : `${said.length} comments`}>
      <div className="flex flex-col gap-2">
        <ReviewThread comments={said} />
        {request}
      </div>
    </Section>
  );
}

const DELIVERY: Record<GateDelivery["status"], { label: string; tone: BadgeTone }> = {
  pending: { label: "Waiting to reach Studio", tone: "warning" },
  sent: { label: "Studio has it", tone: "success" },
  failed: { label: "Didn't reach Studio", tone: "danger" },
  skipped: { label: "Studio didn't need it", tone: "neutral" },
};

const EVENT_LABEL: Record<string, string> = { "account.approved": "Approved", "account.rejected": "Ignored", "account.comment": "Comment" };

/** Whether Studio has heard what was decided. A decision stands here either way. */
export function StudioDeliveries({ deliveries }: { deliveries: GateDelivery[] }) {
  return (
    <ul className="flex flex-col gap-1.5 text-xs">
      {deliveries.map((delivery, index) => (
        <li key={index} className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-fg">{EVENT_LABEL[delivery.event] ?? delivery.event}</span>
          <Badge tone={DELIVERY[delivery.status].tone}>{DELIVERY[delivery.status].label}</Badge>
          {delivery.last_error && delivery.status !== "sent" ? <span className="basis-full break-words text-fg-muted">{delivery.last_error}</span> : null}
        </li>
      ))}
    </ul>
  );
}
