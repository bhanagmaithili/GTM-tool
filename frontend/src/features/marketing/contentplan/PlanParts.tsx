import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { useCan, useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Input, Select, Tag, toast } from "@/shared/ui";
import { type SlotItem, useAddSlot, useStepDone } from "./planApi";
import { missingNames, slotRisk } from "./planFilters";

export function AddPieceDialog({ channels, defaultChannel, onClose }: { channels: string[]; defaultChannel: string; onClose: () => void }) {
  const add = useAddSlot();
  const [channel, setChannel] = useState(defaultChannel || channels[0] || "");
  const [date, setDate] = useState("");
  const [topic, setTopic] = useState("");
  const save = async () => {
    try {
      await add.mutateAsync({ channel, publish_on: date, ...(topic.trim() ? { topic: topic.trim() } : {}) });
      toast.success("Added to To plan.");
      onClose();
    } catch (error) {
      toast.error(error instanceof ApiError && error.status === 404 ? "Adding a piece by hand isn't available yet." : error instanceof Error ? error.message : "That didn't work");
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side="right" title="Add an unplanned piece">
      <div className="flex flex-col gap-4">
        <p className="text-sm text-fg-muted">A piece you add by hand lands in To plan. Pick a working day; write its brief there. Nothing starts until its day.</p>
        <Field label="Channel">
          <Select value={channel} onChange={(e) => setChannel(e.target.value)}>
            {channels.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Publish date">
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label="Topic (optional)">
          <Input value={topic} onChange={(e) => setTopic(e.target.value)} />
        </Field>
        <div className="flex gap-2">
          <Button disabled={add.isPending || !channel || !date} onClick={save}>
            Add to To plan
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

/** One slot's buttons: Run now (admin, starts the agent) and Write it myself (a planner writes the piece by hand: no drafter, nothing paid). Neither shows for a slot that already has its piece, is Done or is a project. */
export function SlotActions({ item, onRun, onWrite, busy }: { item: SlotItem; onRun?: (id: string) => void; onWrite?: (id: string) => void; busy?: string | null }) {
  const [sure, setSure] = useState(false);
  if (item.piece_id || item.lane === "done" || item.project) return null;
  const name = `${item.channel ?? item.sequence_name}, ${item.publish_on ?? "no date"}`;
  const press = (act: (id: string) => void) => (e: React.MouseEvent) => { e.stopPropagation(); act(item.run_id); };
  if (sure && onWrite) {
    return (
      <span className="flex flex-wrap items-center gap-1" onClick={(e) => e.stopPropagation()}>
        <span className="text-xs text-fg-muted">You write it. No agent draft, no checker run.</span>
        <Button variant="primary" size="sm" disabled={busy === item.run_id} aria-label={`Confirm write it myself: ${name}`} onClick={(e) => { setSure(false); press(onWrite)(e); }}>Yes, I'll write it</Button>
        <Button variant="secondary" size="sm" onClick={() => setSure(false)}>Cancel</Button>
      </span>
    );
  }
  return (
    <span className="flex flex-wrap gap-1">
      {onWrite ? <Button variant="secondary" size="sm" disabled={busy === item.run_id} aria-label={`Write it myself: ${name}`} onClick={(e) => { e.stopPropagation(); setSure(true); }}>Write it myself</Button> : null}
      {onRun ? <Button variant="secondary" size="sm" disabled={busy === item.run_id} aria-label={`Run now: ${name}`} onClick={press(onRun)}>Run now</Button> : null}
    </span>
  );
}

/** A PROJECT slot (people steps, no draft): the button for its CURRENT step, shown to the person it is on or a marketing admin: Mark done, Approve (Approval step) or Launch with a date (Launch step). */
export function ProjectStepButton({ item }: { item: SlotItem }) {
  const me = useMe();
  const admin = useCan("marketing_admin");
  const done = useStepDone();
  const [date, setDate] = useState("");
  if (!item.project || item.lane === "done" || !(admin || (me.data?.id && me.data.id === item.step_person_id))) return null;
  const launch = item.step_kind === "publish";
  const label = launch ? "Launch" : item.step_kind === "approve" ? "Approve" : "Mark done";
  return (
    <span className="mt-2 flex flex-wrap items-center gap-2" onClick={(e) => e.stopPropagation()}>
      {launch ? <Input type="date" aria-label="Launch date" value={date} onChange={(e) => setDate(e.target.value)} className="h-8 w-36" /> : null}
      <Button variant="primary" size="sm" disabled={done.isPending || (launch && !date)} onClick={() => done.mutate({ runId: item.run_id, launchOn: launch ? date : undefined })}>
        {label}
      </Button>
    </span>
  );
}

/** Overdue or At risk on a slot, with the reason; nothing when the slot is on time or done. */
export function RiskTag({ item }: { item: SlotItem }) {
  const risk = slotRisk(item);
  if (!risk) return null;
  return (
    <span className="mt-1 flex flex-col items-start gap-0.5">
      <Tag color={risk.level === "overdue" ? "red" : "amber"}>{risk.level === "overdue" ? "Overdue" : "At risk"}</Tag>
      <span className="max-w-[14rem] text-xs text-fg-muted">{risk.text}</span>
    </span>
  );
}

/** What a To plan slot still needs: the count, and the fields by name. */
export function MissingList({ item }: { item: SlotItem }) {
  return (
    <span>
      <Tag color="amber">{item.missing.length} to fill in</Tag>
      {item.missing.length ? <span className="mt-1 block max-w-[14rem] text-xs text-fg-muted">Missing: {missingNames(item.missing).join(", ")}</span> : null}
    </span>
  );
}
