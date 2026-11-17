import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  getGetExpansionPlayQueryKey,
  getListExpansionMilestonesQueryKey,
  getListExpansionPlaysQueryKey,
  useAcceptExpansionPlay,
  useDeclineExpansionPlay,
  useGetExpansionPlay,
} from "@/shared/api/generated/expansion/expansion";
import type { ExpansionPlayDetail as PlayDetailData } from "@/shared/api/generated/model";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Field, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { kindLabel, PLAY_STATUS } from "./expansion";
import { PlayHandoff } from "./PlayHandoff";

/** One play card: what raised it, accept or decline it (final, with the reason), and its log. Accepting hands the customer to its AE (a deal and a draft email; nothing is sent). */
export function PlayDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const play = useGetExpansionPlay(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={play.data ? play.data.account.name : "Play card"}>
      {play.isLoading ? <Skeleton className="h-64" /> : play.error || !play.data ? <ErrorState title="Couldn't open this play" /> : <Body play={play.data} />}
    </Dialog>
  );
}

function Body({ play }: { play: PlayDetailData }) {
  const queryClient = useQueryClient();
  const accept = useAcceptExpansionPlay();
  const decline = useDeclineExpansionPlay();
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const shown = PLAY_STATUS[play.status] ?? { label: play.status, color: "gray" as const };
  const busy = accept.isPending || decline.isPending;

  const decide = async (accepted: boolean) => {
    setTried(true);
    if (!accepted && !note.trim()) return;
    try {
      const data = { note: note.trim() || null };
      await (accepted ? accept.mutateAsync({ playId: play.id, data }) : decline.mutateAsync({ playId: play.id, data }));
      toast.success(accepted ? "Play accepted" : "Play declined");
      for (const key of [getGetExpansionPlayQueryKey(play.id), getListExpansionPlaysQueryKey(), getListExpansionMilestonesQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
        <Tag color={shown.color}>{shown.label}</Tag>
        <span>
          {kindLabel(play.milestone.kind)}: {play.milestone.title}
        </span>
        {play.milestone.happened_on ? <span>· {formatDate(play.milestone.happened_on)}</span> : null}
      </div>
      <p className="text-sm">{play.title}</p>
      {play.status === "proposed" ? (
        <>
          <Field label="Note (needed to decline)">
            <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} aria-invalid={tried && !note.trim() ? true : undefined} />
          </Field>
          {tried && !note.trim() ? <p className="text-sm text-danger">Say why you are declining it.</p> : null}
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" disabled={busy} onClick={() => void decide(true)}>
              Accept
            </Button>
            <Button disabled={busy} onClick={() => void decide(false)}>
              Decline
            </Button>
          </div>
          <p className="text-xs text-fg-muted">Accepting records the decision, closes its task, makes an expansion deal for the account’s AE and puts a draft email on their Review & send. Nothing is sent.</p>
        </>
      ) : (
        <p className="text-sm text-fg-muted">
          {shown.label} by {play.decided_by?.name ?? "someone"}
          {play.decided_on ? ` on ${formatDate(play.decided_on)}` : ""}
          {play.decision_note ? `: ${play.decision_note}` : ""}
        </p>
      )}
      <PlayHandoff play={play} />
      <section aria-label="Log">
        <h3 className="mb-1 text-sm font-medium">Log</h3>
        <ul className="flex flex-col gap-1 text-sm text-fg-muted">
          {play.events.map((event) => (
            <li key={event.id}>
              {formatDateTime(event.created_at)} · {event.by?.name ?? "The CRM"} · {event.kind}
              {event.body ? `: ${event.body}` : ""}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
