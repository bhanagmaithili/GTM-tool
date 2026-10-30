import { Plug } from "lucide-react";
import { useState } from "react";

import { addSourcingSlot, checkSourcingSlot, saveSourcingSlot } from "@/shared/api/generated/sourcing/sourcing";
import type { SlotRead, SourcingSettingsView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Input, Select, Switch, toast } from "@/shared/ui";
import { RUN_STATUS_LABEL, runSummary, runTone } from "@/features/sourcing/runLabels";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

type Saved = (view: SourcingSettingsView) => void;

function complain(error: unknown, fallback: string) {
  toast.error(isApiError(error) ? error.message : fallback);
}

function SlotRow({ slot, editable, onSaved, onOpenLog }: { slot: SlotRead; editable: boolean; onSaved: Saved; onOpenLog: () => void }) {
  const [studioId, setStudioId] = useState(slot.studio_id ?? "");
  const [schedule, setSchedule] = useState(slot.schedule);
  const [busy, setBusy] = useState(false);
  const save = async (body: Parameters<typeof saveSourcingSlot>[1], message?: string) => {
    setBusy(true);
    try {
      onSaved(await saveSourcingSlot(slot.key, body));
      if (message) toast.success(message);
    } catch (error) {
      complain(error, "Couldn't save this slot");
    } finally {
      setBusy(false);
    }
  };
  const check = async () => {
    setBusy(true);
    try {
      const result = await checkSourcingSlot(slot.key);
      if (result.ok === true) toast.success(result.message);
      else if (result.ok === false) toast.error(result.message);
      else toast.info(result.message);
    } catch (error) {
      complain(error, "Couldn't check this ID");
    } finally {
      setBusy(false);
    }
  };
  const dirty = studioId.trim() !== (slot.studio_id ?? "") || schedule.trim() !== slot.schedule;
  return (
    <div className="flex flex-col gap-2 px-4 py-3">
      <div className="flex items-center justify-between gap-3">
        <span className="min-w-0 font-mono text-sm break-all text-fg">{slot.key}</span>
        <Switch checked={slot.enabled} disabled={!editable || busy} label={`${slot.key} ${slot.enabled ? "on" : "off"}`} onChange={(enabled) => save({ enabled })} />
      </div>
      <div className="grid gap-2 xl:grid-cols-[8rem_minmax(0,1fr)_minmax(0,1fr)]">
        <Select aria-label={`${slot.key} type`} value={slot.kind} disabled={!editable || busy} onChange={(event) => save({ kind: event.target.value as SlotRead["kind"] })}>
          <option value="workflow">Workflow</option>
          <option value="agent">Agent</option>
        </Select>
        <Input aria-label={`${slot.key} Studio ID`} placeholder="Studio ID" value={studioId} disabled={!editable} onChange={(event) => setStudioId(event.target.value)} className="font-mono" />
        <Input aria-label={`${slot.key} schedule`} placeholder="When it runs" value={schedule} disabled={!editable} onChange={(event) => setSchedule(event.target.value)} />
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
        {slot.last_run ? (
          <>
            <Badge tone={runTone(slot.last_run.status)}>{RUN_STATUS_LABEL[slot.last_run.status]}</Badge>
            <button type="button" className="text-accent hover:underline" onClick={onOpenLog}>
              {runSummary(slot.last_run)}
            </button>
          </>
        ) : (
          <span>No runs yet</span>
        )}
        <span className="ml-auto flex gap-2">
          <Button size="sm" variant="ghost" disabled={busy || !slot.studio_id} onClick={check}>
            Check ID
          </Button>
          {editable ? (
            <Button size="sm" disabled={busy || !dirty} onClick={() => save({ studio_id: studioId, schedule }, "Slot saved")}>
              Save
            </Button>
          ) : null}
        </span>
      </div>
    </div>
  );
}

/** The Studio workflows and agents the CRM calls, by ID: swapping one is a settings change, not a deploy. */
export function SlotsCard({ view, onSaved, onOpenLog }: { view: SourcingSettingsView; onSaved: Saved; onOpenLog: () => void }) {
  const [key, setKey] = useState("");
  const [adding, setAdding] = useState(false);
  const add = async () => {
    setAdding(true);
    try {
      onSaved(await addSourcingSlot({ key: key.trim() }));
      setKey("");
    } catch (error) {
      complain(error, "Couldn't add this slot");
    } finally {
      setAdding(false);
    }
  };
  return (
    <SettingsCard title="Job slots" icon={<Plug aria-hidden className="size-4 text-fg-muted" />} description="Each job the CRM runs in Agent Studio, and the ID it runs it with.">
      {view.slots.map((slot) => (
        <SlotRow key={slot.key} slot={slot} editable={view.can_edit} onSaved={onSaved} onOpenLog={onOpenLog} />
      ))}
      {view.can_edit ? (
        <div className="flex flex-wrap items-center gap-2 px-4 py-3">
          <Input aria-label="New slot name" placeholder="New slot, like outbound.send" value={key} onChange={(event) => setKey(event.target.value)} className="min-w-0 flex-1 basis-56 font-mono" />
          <Button size="sm" disabled={adding || !key.trim()} onClick={add}>
            Add slot
          </Button>
        </div>
      ) : null}
    </SettingsCard>
  );
}
