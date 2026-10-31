import { useQueryClient } from "@tanstack/react-query";
import { StickyNote } from "lucide-react";
import { useState } from "react";

import { getGetDealQueryKey, getStageNoteAudio, saveDealWatching, useGetDealStageNotes } from "@/shared/api/generated/deals/deals";
import type { DealDetail, DealOptions, LatestStageNote, StageNoteView, WatchingChangeKeepWatching } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay, formatRelative } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button, Card, CardBody, CardHeader, ErrorState, Input, Segmented, Skeleton, Tag, Tooltip, toast } from "@/shared/ui";
import { DEAL_WON } from "./stageClose";

const WATCHING: { value: WatchingChangeKeepWatching; label: string }[] = [
  { value: "yes", label: "Watching" },
  { value: "no", label: "Not watching" },
  { value: "until", label: "Until a date" },
];

/** The latest note, on the deal card's tooltip. */
export function StageNoteHint({ note }: { note: LatestStageNote }) {
  const text = note.note ?? (note.transcribing ? "A recording, being written out." : "A recording.");
  return (
    <Tooltip
      content={
        <span className="block max-w-72">
          <span className="line-clamp-5 break-words">{text}</span>
          <span className="mt-1 block opacity-70">
            {note.author ?? "Someone"} · {formatDay(note.created_at)}
          </span>
        </span>
      }
    >
      <span aria-label={`Stage note: ${text}`} className="inline-flex items-center text-fg-muted">
        <StickyNote aria-hidden className="size-3.5" />
      </span>
    </Tooltip>
  );
}

function Playback({ noteId }: { noteId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  if (url) return <audio controls src={url} className="mt-1 h-8 w-full max-w-72" />;
  return (
    <Button
      size="sm"
      variant="ghost"
      disabled={loading}
      onClick={async () => {
        setLoading(true);
        try {
          setUrl(URL.createObjectURL(await getStageNoteAudio(noteId)));
        } catch {
          toast.error("The recording didn't load");
        } finally {
          setLoading(false);
        }
      }}
    >
      Play the recording
    </Button>
  );
}

function reasonLabel(value: string, options: DealOptions | undefined): string {
  return value === DEAL_WON ? "Deal won" : (labelOf(options?.close_reasons, value) ?? value);
}

function watchingLabel(note: StageNoteView): string | null {
  if (note.keep_watching === "no") return "Not watching";
  return note.keep_watching === "until" && note.watch_until ? `Watching until ${formatDay(note.watch_until)}` : null;
}

function Note({ note, options, stageLabel }: { note: StageNoteView; options: DealOptions | undefined; stageLabel: (id: string) => string }) {
  const watching = watchingLabel(note);
  return (
    <li className="flex flex-col gap-1 border-t border-line-subtle py-3 first:border-t-0 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <span className="font-medium text-fg">
          {note.from_stage ? `${stageLabel(note.from_stage)} → ` : ""}
          {stageLabel(note.to_stage)}
        </span>
        <Tag>{reasonLabel(note.reason_category, options)}</Tag>
        {note.competitor ? <Tag color="amber">{note.competitor}</Tag> : null}
        {watching ? <Tag>{watching}</Tag> : null}
        <span className="text-xs text-fg-muted">
          {note.author?.name ?? "Someone"} · {formatRelative(note.created_at)}
        </span>
      </div>
      {note.note ? <p className="text-sm break-words whitespace-pre-wrap text-fg">{note.note}</p> : null}
      {note.transcript_status === "pending" ? <p className="text-xs text-fg-muted">The recording is being written out.</p> : null}
      {note.transcript_status === "failed" ? <p className="text-xs text-fg-muted">{note.transcript_error ?? "It couldn't be written out."}</p> : null}
      {note.reengage_trigger ? <p className="text-xs break-words text-fg-muted">Worth re-engaging if: {note.reengage_trigger}</p> : null}
      {note.has_audio ? <Playback noteId={note.id} /> : null}
    </li>
  );
}

/** Whether intent tracking watches the deal, changed without moving it. */
function WatchingControl({ deal, canEdit }: { deal: DealDetail; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [keep, setKeep] = useState<WatchingChangeKeepWatching>(deal.keep_watching ?? "yes");
  const [until, setUntil] = useState(deal.watch_until ?? "");
  const [saving, setSaving] = useState(false);
  const changed = keep !== (deal.keep_watching ?? "yes") || (keep === "until" && until !== (deal.watch_until ?? ""));
  const save = async () => {
    setSaving(true);
    try {
      queryClient.setQueryData(getGetDealQueryKey(deal.id), await saveDealWatching(deal.id, { keep_watching: keep, watch_until: keep === "until" ? until : null }));
      toast.success("Intent tracking changed");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't change intent tracking");
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line-subtle px-4 py-2.5 text-sm">
      <span className="text-fg-muted">Intent tracking</span>
      <Segmented label="Intent tracking" options={WATCHING} value={keep} disabled={!canEdit} onChange={setKeep} />
      {keep === "until" ? <Input type="date" aria-label="Stop watching after" value={until} disabled={!canEdit} onChange={(event) => setUntil(event.target.value)} className="w-40" /> : null}
      {changed ? (
        <Button size="sm" variant="primary" disabled={saving || (keep === "until" && !until)} onClick={save}>
          Save
        </Button>
      ) : null}
    </div>
  );
}

/** Every note left on the way into a stage, for the deal's History tab. */
export function DealStageNotes({ deal, options, canEdit }: { deal: DealDetail; options: DealOptions | undefined; canEdit: boolean }) {
  const query = useGetDealStageNotes(deal.id);
  const stageLabel = (id: string) => options?.stages.find((stage) => stage.id === id)?.label ?? id;
  return (
    <Card>
      <CardHeader title="Stage notes" />
      <WatchingControl key={`${deal.keep_watching}:${deal.watch_until}`} deal={deal} canEdit={canEdit} />
      <CardBody>
        {query.isLoading ? <Skeleton className="h-16" /> : null}
        {query.error ? <ErrorState title="The notes didn't load" /> : null}
        {query.data && !query.data.length ? <p className="text-sm text-fg-muted">No notes yet. They're added when a deal moves into a stage that needs one.</p> : null}
        {query.data?.length ? (
          <ul className="flex flex-col">
            {query.data.map((note) => (
              <Note key={note.id} note={note} options={options} stageLabel={stageLabel} />
            ))}
          </ul>
        ) : null}
      </CardBody>
    </Card>
  );
}
