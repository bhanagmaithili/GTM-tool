import { useQueryClient } from "@tanstack/react-query";
import { CalendarClock, ExternalLink, Mic, PhoneCall, Trash2 } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { getListCallsQueryKey, useGetCallOptions, useListCalls } from "@/shared/api/generated/calls/calls";
import type { CallEntry, CallOptions, Recording } from "@/shared/api/generated/model";
import { deleteRecording } from "@/shared/api/legacyCalls";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, Skeleton, Tag, toast } from "@/shared/ui";
import { DebriefWithZippy } from "./DebriefWithZippy";
import { Transcript } from "./Transcript";

const FIVE_MINUTES = 5 * 60_000;

function minutes(seconds: number | null): string | null {
  if (!seconds) return null;
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

function RecordingBlock({ recording, options, who = null }: { recording: Recording; options: CallOptions | undefined; who?: string | null }) {
  const queryClient = useQueryClient();
  const remove = async () => {
    if (!window.confirm("Delete this recording? It disappears from the CRM; the audit log keeps who deleted it.")) return;
    try {
      await deleteRecording(recording.id);
      void queryClient.invalidateQueries({ queryKey: getListCallsQueryKey() });
      toast.success("Recording deleted");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The recording wasn't deleted");
    }
  };
  const failed = recording.status === "failed";
  return (
    <div className="mt-2 flex flex-col gap-1.5 rounded-md border border-line bg-surface-raised p-2.5 text-sm">
      <div className="flex flex-wrap items-center gap-1.5">
        <Mic aria-hidden className="size-3.5 text-fg-muted" />
        <span className="text-fg-muted">Recording{minutes(recording.duration_seconds) ? ` · ${minutes(recording.duration_seconds)}` : ""}</span>
        {failed ? <Tag color="red">Transcription failed</Tag> : recording.status !== "ready" ? <Tag color="amber">Processing</Tag> : null}
        {recording.ai_disposition ? (
          <Tag color={colorOf(options?.dispositions, recording.ai_disposition)}>
            AI: {labelOf(options?.dispositions, recording.ai_disposition)}
            {recording.ai_confidence !== null ? ` · ${Math.round(recording.ai_confidence * 100)}%` : ""}
          </Tag>
        ) : null}
        <span className="flex-1" />
        <DebriefWithZippy recording={recording} who={who} />
        {recording.mine ? (
          <Button size="icon" variant="ghost" aria-label="Delete recording" onClick={() => void remove()}>
            <Trash2 />
          </Button>
        ) : null}
      </div>
      {failed && recording.failure_reason ? <p className="text-danger">{recording.failure_reason}</p> : null}
      {recording.ai_summary ? <p className="text-fg">{recording.ai_summary}</p> : null}
      <Transcript recording={recording} />
    </div>
  );
}

function CallRow({ call, options, now, showProspect }: { call: CallEntry; options: CallOptions | undefined; now: Date; showProspect: boolean }) {
  const who = call.actor?.name ?? call.actor_name;
  return (
    <li className="flex gap-3 py-3">
      <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-surface-overlay text-fg-muted">
        <PhoneCall aria-hidden className="size-3.5" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5 text-sm">
          {call.disposition ? <Tag color={colorOf(options?.dispositions, call.disposition)}>{labelOf(options?.dispositions, call.disposition)}</Tag> : null}
          {call.outcome ? <Tag color={colorOf(options?.outcomes, call.outcome)}>{labelOf(options?.outcomes, call.outcome)}</Tag> : null}
          {showProspect && call.prospect ? (
            <Link to={`/prospects/${call.prospect.id}`} className="font-medium text-fg hover:underline">
              {call.prospect.name}
            </Link>
          ) : null}
          <span className="text-xs text-fg-subtle" title={formatDateTime(call.at)}>
            {formatRelative(call.at, now)}
            {who ? ` · ${who}` : ""}
            {minutes(call.duration_seconds) ? ` · ${minutes(call.duration_seconds)}` : ""}
          </span>
        </div>
        {call.notes ? <p className="mt-1 text-sm whitespace-pre-wrap text-fg">{call.notes}</p> : null}
        {call.summary ? <p className="mt-1 text-sm text-fg-muted">{call.summary}</p> : null}
        <div className="mt-1 flex flex-wrap gap-3 text-xs text-fg-muted">
          {call.follow_up_at ? (
            <span className="inline-flex items-center gap-1">
              <CalendarClock aria-hidden className="size-3" /> Follow up {formatDateTime(call.follow_up_at)}
            </span>
          ) : null}
          {call.recording_url ? (
            <a href={call.recording_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-fg">
              Listen in Aircall <ExternalLink aria-hidden className="size-3" />
            </a>
          ) : null}
        </div>
        {call.recording ? <RecordingBlock recording={call.recording} options={options} who={call.prospect?.name ?? null} /> : null}
      </div>
    </li>
  );
}

interface Props {
  prospectId?: string;
  dealId?: string;
  action?: ReactNode;
}

/** Every call with the outcome, the notes, and the recording's AI summary and transcript. */
export function CallHistory({ prospectId, dealId, action }: Props) {
  const now = useNow();
  const { data: options } = useGetCallOptions({ query: { staleTime: FIVE_MINUTES } });
  const calls = useListCalls(prospectId ? { prospect_id: prospectId, limit: 50 } : { deal_id: dealId, limit: 50 });

  if (calls.isLoading) {
    return (
      <div className="flex flex-col gap-3 py-4">
        <Skeleton className="h-14" />
        <Skeleton className="h-14" />
      </div>
    );
  }
  if (calls.error || !calls.data) {
    return <ErrorState title="Calls didn't load" action={<Button onClick={() => void calls.refetch()}>Retry</Button>} />;
  }
  const { items, unlinked_recordings: loose, stats } = calls.data;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-fg-muted">
          {stats.total ? `${stats.total} ${stats.total === 1 ? "call" : "calls"} · ${stats.connected} connected${stats.last_at ? ` · latest ${formatRelative(stats.last_at, now)}` : ""}` : "No calls yet"}
        </p>
        <span className="flex-1" />
        {action}
      </div>
      {loose.length ? (
        <section aria-label="Recordings not attached to a call">
          <h3 className="text-xs font-medium text-fg-muted">Recordings not saved with a call</h3>
          {loose.map((recording) => (
            <RecordingBlock key={recording.id} recording={recording} options={options} />
          ))}
        </section>
      ) : null}
      {items.length ? (
        <ul className="divide-y divide-line-subtle">
          {items.map((call) => (
            <CallRow key={call.id} call={call} options={options} now={now} showProspect={Boolean(dealId)} />
          ))}
        </ul>
      ) : !loose.length ? (
        <EmptyState title="No calls logged yet" description="Calls made here or in Aircall show up with their outcome, notes and recording." />
      ) : null}
    </div>
  );
}
