import { BellPlus, CalendarDays, ListPlus, MoreHorizontal, Trash2 } from "lucide-react";
import { useState } from "react";

import { defaultFollowUp, fromLocalInput } from "@/features/calls/callRules";
import { useListSequences } from "@/shared/api/generated/outreach/outreach";
import type { MeRead, ProspectListItem, ProspectOptions } from "@/shared/api/generated/model";
import { createReminders } from "@/shared/api/legacyCalls";
import { enrollProspect } from "@/shared/api/legacyOutreach";
import { deleteProspects, tagEvent } from "@/shared/api/legacyProspects";
import { formatNumber } from "@/shared/lib/format";
import type { Selection } from "@/shared/lib/useRowSelection";
import { Button, Dialog, Field, Input, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Select, toast } from "@/shared/ui";
import { useRefreshProspects } from "./useRefreshProspects";

type Action = "sequence" | "followup" | "event" | "delete";
const MAX_ENROLL = 500;
const PARALLEL = 5;

function chunks<T>(items: T[], size: number): T[][] {
  return Array.from({ length: Math.ceil(items.length / size) }, (_, index) => items.slice(index * size, index * size + size));
}

const plural = (count: number, word: string) => `${formatNumber(count)} ${count === 1 ? word : `${word}s`}`;

interface Props {
  selection: Selection<ProspectListItem>;
  options: ProspectOptions | undefined;
  me: MeRead | undefined;
}

/** The rarer bulk actions: start a sequence, set follow-ups, tag an event, delete. */
export function ProspectBulkMore({ selection, options, me }: Props) {
  const refresh = useRefreshProspects();
  const sequences = useListSequences({ query: { staleTime: 60_000 } });
  const [action, setAction] = useState<Action | null>(null);
  const [busy, setBusy] = useState(false);
  const [sequenceId, setSequenceId] = useState("");
  const [followUp, setFollowUp] = useState(() => defaultFollowUp(10));
  const [note, setNote] = useState("Follow-up");
  const [event, setEvent] = useState("");
  const canDelete = Boolean(me && !me.impersonated_by && (me.is_admin || me.role === "ae" || me.role === "sdr"));

  const run = async (work: (ids: string[]) => Promise<string>) => {
    setBusy(true);
    try {
      const ids = (await selection.resolve()).map((row) => row.id);
      toast.success(await work(ids));
      setAction(null);
      selection.clear();
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    } finally {
      setBusy(false);
    }
  };

  const enroll = () =>
    run(async (ids) => {
      if (ids.length > MAX_ENROLL) throw new Error(`Enroll at most ${MAX_ENROLL} at a time; narrow the filters first`);
      let added = 0;
      const failed: string[] = [];
      for (const batch of chunks(ids, PARALLEL)) {
        const results = await Promise.allSettled(batch.map((id) => enrollProspect(id, sequenceId)));
        results.forEach((result) => (result.status === "fulfilled" ? (added += 1) : failed.push(result.reason instanceof Error ? result.reason.message : "failed")));
      }
      const reasons = [...new Set(failed)].slice(0, 2).join("; ");
      return `${plural(added, "prospect")} added to the sequence${failed.length ? `; ${formatNumber(failed.length)} skipped (${reasons})` : ""}`;
    });

  const remind = () =>
    run(async (ids) => {
      const due = fromLocalInput(followUp);
      if (!due) throw new Error("Pick when to follow up");
      let created = 0;
      for (const batch of chunks(ids, 500)) created += (await createReminders(batch, note.trim() || "Follow-up", due)).created;
      return `${plural(created, "follow-up")} set`;
    });

  const tag = () =>
    run(async (ids) => {
      let changed = 0;
      for (const batch of chunks(ids, 500)) changed += (await tagEvent(event.trim(), batch)).contacts_changed;
      return `${plural(changed, "prospect")} tagged with ${event.trim()} (their accounts too)`;
    });

  const remove = () =>
    run(async (ids) => {
      let deleted = 0;
      for (const batch of chunks(ids, 2000)) deleted += (await deleteProspects(batch)).deleted;
      return `${plural(deleted, "prospect")} deleted`;
    });

  const count = selection.isAll ? `all ${formatNumber(selection.count)}` : formatNumber(selection.count);
  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm">
            <MoreHorizontal /> More
          </Button>
        </MenuTrigger>
        <MenuContent>
          <MenuItem onSelect={() => setAction("sequence")}>
            <ListPlus /> Add to a sequence
          </MenuItem>
          <MenuItem onSelect={() => setAction("followup")}>
            <BellPlus /> Set a follow-up
          </MenuItem>
          <MenuItem onSelect={() => setAction("event")}>
            <CalendarDays /> Tag with an event
          </MenuItem>
          {canDelete ? (
            <>
              <MenuSeparator />
              <MenuItem className="text-danger" onSelect={() => setAction("delete")}>
                <Trash2 /> Delete
              </MenuItem>
            </>
          ) : null}
        </MenuContent>
      </Menu>
      <Dialog
        open={action !== null}
        onOpenChange={(open) => !open && !busy && setAction(null)}
        title={
          action === "sequence" ? `Add ${count} to a sequence` : action === "followup" ? `Set a follow-up for ${count}` : action === "event" ? `Tag ${count} with an event` : `Delete ${count} prospects?`
        }
        description={
          action === "sequence"
            ? "Each gets step 1 in Tasks. Anyone already in a sequence, or marked DNC, booked or bounced, is skipped."
            : action === "followup"
              ? "One reminder per prospect, for whoever owns them."
              : action === "event"
                ? "Their accounts are tagged too, for event reporting."
                : action === "delete"
                  ? "Their deals and activity history stay; their sequences, tasks, reminders, stakeholder links and call recordings are deleted. This can't be undone."
                  : undefined
        }
        footer={
          <Button
            variant={action === "delete" ? "danger" : "primary"}
            loading={busy}
            disabled={(action === "sequence" && !sequenceId) || (action === "event" && !event.trim())}
            onClick={() => void (action === "sequence" ? enroll() : action === "followup" ? remind() : action === "event" ? tag() : remove())}
          >
            {action === "delete" ? "Delete" : "Apply"}
          </Button>
        }
      >
        {action === "sequence" ? (
          <Select aria-label="Sequence" value={sequenceId} onChange={(e) => setSequenceId(e.target.value)}>
            <option value="">Pick a sequence…</option>
            {sequences.data?.map((sequence) => (
              <option key={sequence.id} value={sequence.id} disabled={!sequence.step_count}>
                {sequence.name} · {sequence.step_count} steps
              </option>
            ))}
          </Select>
        ) : action === "followup" ? (
          <div className="flex flex-col gap-3">
            <Field label="When">
              <Input type="datetime-local" value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
            </Field>
            <Field label="Note">
              <Input value={note} onChange={(e) => setNote(e.target.value)} />
            </Field>
          </div>
        ) : action === "event" ? (
          <Field label="Event" hint="Pick one the team already uses, or type a new one.">
            <Input list="prospect-events" value={event} onChange={(e) => setEvent(e.target.value)} placeholder="CS Summit, London" />
          </Field>
        ) : null}
        <datalist id="prospect-events">
          {options?.events.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
      </Dialog>
    </>
  );
}
