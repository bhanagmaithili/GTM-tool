import { useState } from "react";

import { useMe } from "@/shared/session/me";
import { EmptyState, ErrorState, Segmented, Skeleton } from "@/shared/ui";
import { FILTERS, STATUS } from "./backlog";
import { AcceptStepCard } from "./AcceptStepCard";
import { type BacklogChannel, type BacklogStatus, useAcceptStep, useBacklogItems } from "./backlogApi";
import { BacklogRow } from "./BacklogRow";
import { ItemDialog } from "./ItemDialog";

/** TEMPORARY, from the shell piece (P2): the ideas of one channel as today's status list. The ideas piece (P3) replaces this whole file with the three tabs (To review, Up next, Used & rejected), the idea card and the Channel settings drawer; the props are the agreed ones. */
export function IdeaTabs({ channel, canAct }: { channel: BacklogChannel; canAct: boolean }) {
  const [status, setStatus] = useState<BacklogStatus>("suggested");
  const [open, setOpen] = useState<string | null>(null);
  const items = useBacklogItems(channel.id, status);
  const { data: me } = useMe();
  const acceptStep = useAcceptStep();
  return (
    <div className="flex flex-col gap-4">
      {me?.is_admin && acceptStep.data ? <AcceptStepCard key={String(acceptStep.data.on) + (acceptStep.data.role ?? acceptStep.data.approver?.id ?? "")} step={acceptStep.data} /> : null}
      <div className="max-w-full min-w-0 self-start overflow-x-auto">
        <Segmented label="Show" options={FILTERS.map((f) => ({ ...f, label: `${f.label} (${channel.counters[f.value] ?? 0})` }))} value={status} onChange={setStatus} />
      </div>
      {items.isLoading ? (
        <Skeleton className="h-40" />
      ) : items.error || !items.data ? (
        <ErrorState title="Couldn't load the ideas" />
      ) : items.data.length === 0 ? (
        <EmptyState title={`Nothing ${STATUS[status].label.toLowerCase()}`} description={status === "accepted" ? "Accept a suggestion or add an idea: the next accepted idea is the theme of the next run." : "Nothing here at the moment."} />
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line-subtle bg-surface">
          {items.data.map((item) => (
            <li key={item.id}>
              <BacklogRow item={canAct ? item : { ...item, can_manage: false }} onOpen={() => setOpen(item.id)} />
            </li>
          ))}
        </ul>
      )}
      {open ? <ItemDialog id={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
