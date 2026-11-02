import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getGetFeedbackAudioUrl, getGetFeedbackQueryKey, getGetFeedbackSummaryQueryKey, useChangeFeedback } from "@/shared/api/generated/feedback/feedback";
import type { FeedbackItem, FeedbackItemStatus } from "@/shared/api/generated/model";
import { apiBlob, isApiError } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Card, CardBody, Field, Segmented, Tag, Textarea, toast } from "@/shared/ui";
import { STATUS_LABEL } from "./statuses";

const STATUSES = (Object.keys(STATUS_LABEL) as FeedbackItemStatus[]).map((value) => ({ value, label: STATUS_LABEL[value] }));

function Playback({ feedbackId }: { feedbackId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  if (url) return <audio controls autoPlay src={url} aria-label="Voice note" className="h-9 w-full max-w-96" />;
  return (
    <Button
      size="sm"
      disabled={loading}
      onClick={async () => {
        setLoading(true);
        try {
          setUrl(URL.createObjectURL(await apiBlob(getGetFeedbackAudioUrl(feedbackId))));
        } catch {
          toast.error("The voice note didn't load");
        } finally {
          setLoading(false);
        }
      }}
    >
      Play the voice note
    </Button>
  );
}

function Words({ item }: { item: FeedbackItem }) {
  return (
    <>
      {item.text ? <p className="whitespace-pre-wrap break-words text-fg">{item.text}</p> : null}
      {item.has_audio ? (
        <div className="flex flex-col items-start gap-1.5">
          <Playback feedbackId={item.id} />
          {item.transcript ? <p className="whitespace-pre-wrap break-words text-fg">{item.transcript}</p> : null}
          {item.transcript_status === "pending" ? <p className="text-xs text-fg-muted">Being written out. This takes a minute or two.</p> : null}
          {item.transcript_status === "failed" ? <p className="text-xs text-fg-muted">{item.transcript_error} You can still play it.</p> : null}
        </div>
      ) : null}
    </>
  );
}

/** One person's feedback: what they said and where they were, then what's being done about it. */
export function FeedbackCard({ item, now }: { item: FeedbackItem; now: Date }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState(item.note ?? "");
  useEffect(() => setNote(item.note ?? ""), [item.note]);
  const change = useChangeFeedback({
    mutation: {
      onSuccess: () => Promise.all([queryClient.invalidateQueries({ queryKey: getGetFeedbackQueryKey() }), queryClient.invalidateQueries({ queryKey: getGetFeedbackSummaryQueryKey() })]),
      onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
    },
  });
  const samePage = item.page.startsWith("/") && !item.page.startsWith("//");
  const saveNote = () => {
    if (note.trim() !== (item.note ?? "")) change.mutate({ feedbackId: item.id, data: { note: note.trim() } });
  };

  return (
    <Card>
      <CardBody className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium text-fg">{item.sender ?? "Someone who's left"}</span>
          {item.viewing_as ? <Tag>Viewing as {item.viewing_as}</Tag> : null}
          <span className="text-xs text-fg-muted" title={formatDateTime(item.created_at)}>
            {formatRelative(item.created_at, now)}
          </span>
          <span className="text-xs text-fg-subtle">on</span>
          {samePage ? (
            <Link to={item.page} className="min-w-0 truncate text-xs text-fg-muted underline underline-offset-2 hover:text-fg">
              {item.page}
            </Link>
          ) : (
            <span className="min-w-0 truncate text-xs text-fg-muted">{item.page}</span>
          )}
        </div>
        <Words item={item} />
        <div className="flex flex-col gap-2 border-t border-line-subtle pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Segmented label="Status" options={STATUSES} value={item.status} disabled={change.isPending} onChange={(status) => change.mutate({ feedbackId: item.id, data: { status } })} />
            {item.handled_by && item.handled_at ? (
              <span className="text-xs text-fg-subtle">
                Last changed by {item.handled_by}, {formatRelative(item.handled_at, now)}
              </span>
            ) : null}
          </div>
          <Field label="Note">
            <Textarea rows={2} maxLength={2000} className="min-h-14" value={note} placeholder="What's being done, or why not" onChange={(event) => setNote(event.target.value)} onBlur={saveNote} />
          </Field>
        </div>
      </CardBody>
    </Card>
  );
}
