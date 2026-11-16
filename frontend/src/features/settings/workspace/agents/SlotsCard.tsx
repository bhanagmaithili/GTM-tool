import { Plug } from "lucide-react";
import { useState } from "react";

import { addSourcingSlot, checkSourcingSlot, saveSourcingSlot } from "@/shared/api/generated/sourcing/sourcing";
import type { SlotRead, SourcingSettingsView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Input, Select, Switch, toast } from "@/shared/ui";
import { RUN_STATUS_LABEL, runSummary, runTone } from "@/features/sourcing/runLabels";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

type Saved = (view: SourcingSettingsView) => void;

/** Plain names for slots that have one; the key stays visible beside it. */
const SLOT_LABELS: Record<string, string> = { "marketing.qualify": "Marketing lead qualification" };

function complain(error: unknown, fallback: string) {
  toast.error(isApiError(error) ? error.message : fallback);
}

function SlotRow({ slot, editable, onSaved, onOpenLog }: { slot: SlotRead; editable: boolean; onSaved: Saved; onOpenLog: () => void }) {
  const [studioId, setStudioId] = useState(slot.studio_id ?? "");
  const [webhook, setWebhook] = useState("");
  const [minutes, setMinutes] = useState(slot.max_run_minutes?.toString() ?? "");
  const [schedule, setSchedule] = useState(slot.schedule);
  const agent = slot.kind === "agent";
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
      complain(error, "Couldn't check this");
    } finally {
      setBusy(false);
    }
  };
  const savedMinutes = slot.max_run_minutes?.toString() ?? "";
  const dirty = (agent ? studioId.trim() !== (slot.studio_id ?? "") : Boolean(webhook.trim())) || schedule.trim() !== slot.schedule || minutes.trim() !== savedMinutes;
  const saveAll = async () => {
    await save({ ...(agent ? { studio_id: studioId } : webhook.trim() ? { webhook_url: webhook.trim() } : {}), schedule, max_run_minutes: minutes.trim() ? Number(minutes) : null }, "Slot saved");
    setWebhook("");
  };
  return (
    <div className="flex flex-col gap-2 px-4 py-3">
      <div className="flex items-center justify-between gap-3">
        <span className="min-w-0 text-sm break-all text-fg">{SLOT_LABELS[slot.key] ? <>{SLOT_LABELS[slot.key]} <span className="font-mono text-xs text-fg-muted">({slot.key})</span></> : <span className="font-mono">{slot.key}</span>}</span>
        <Switch checked={slot.enabled} disabled={!editable || busy} label={`${slot.key} ${slot.enabled ? "on" : "off"}`} onChange={(enabled) => save({ enabled })} />
      </div>
      <div className="grid gap-2 xl:grid-cols-[8rem_minmax(0,1fr)_minmax(0,1fr)]">
        <Select aria-label={`${slot.key} type`} value={slot.kind} disabled={!editable || busy} onChange={(event) => save({ kind: event.target.value as SlotRead["kind"] })}>
          <option value="workflow">Workflow</option>
          <option value="agent">Agent</option>
        </Select>
        {agent ? (
          <Input aria-label={`${slot.key} agent ID`} placeholder="Agent ID" value={studioId} disabled={!editable} onChange={(event) => setStudioId(event.target.value)} className="font-mono" />
        ) : (
          <Input type="password" autoComplete="off" aria-label={`${slot.key} webhook`} placeholder={slot.webhook_set ? `Webhook set (${slot.webhook_hint}). Paste a new one to replace it.` : "Webhook address from Studio's Triggers page"} value={webhook} disabled={!editable} onChange={(event) => setWebhook(event.target.value)} className="font-mono" />
        )}
        <Input aria-label={`${slot.key} schedule`} placeholder="When it runs" value={schedule} disabled={!editable} onChange={(event) => setSchedule(event.target.value)} />
      </div>
      <label className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
        Marked no result after
        <Input type="number" min={1} max={2880} aria-label={`${slot.key} max run time in minutes`} value={minutes} placeholder={String(slot.default_max_run_minutes)} disabled={!editable} onChange={(event) => setMinutes(event.target.value)} className="h-7 w-20" />
        minutes{slot.key === "prospecting" ? ", per 10 accounts" : ""}
      </label>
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
          <Button size="sm" variant="ghost" disabled={busy || !(agent ? slot.studio_id : slot.webhook_set)} onClick={check}>
            Check format
          </Button>
          {editable && !agent && slot.webhook_set ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => save({ webhook_url: "" }, "Webhook removed")}>
              Remove webhook
            </Button>
          ) : null}
          {editable ? (
            <Button size="sm" disabled={busy || !dirty} onClick={() => void saveAll()}>
              Save
            </Button>
          ) : null}
        </span>
      </div>
    </div>
  );
}

/** Partnerships' own jobs (spec 46.12) are listed together, below the rest. */
const isPartnerSlot = (key: string) => key.startsWith("partner.");

/** The Studio workflows and agents the CRM calls: a webhook for a workflow, an ID for an agent. Swapping one is a settings change, not a deploy. */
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
    <SettingsCard tour="job-slots" title="Job slots" icon={<Plug aria-hidden className="size-4 text-fg-muted" />} description="Each job the CRM runs in Agent Studio, and the webhook or agent ID it runs it with.">
      {view.slots.filter((slot) => !isPartnerSlot(slot.key)).map((slot) => (
        <SlotRow key={slot.key} slot={slot} editable={view.can_edit} onSaved={onSaved} onOpenLog={onOpenLog} />
      ))}
      {view.slots.some((slot) => isPartnerSlot(slot.key)) ? (
        <div data-tour="partner-job-slots">
          <p className="border-t border-line px-4 pt-3 pb-1 text-xs font-medium text-fg-muted">Partnerships: off until its webhook or agent ID is in and it&apos;s turned on</p>
          {view.slots.filter((slot) => isPartnerSlot(slot.key)).map((slot) => (
            <SlotRow key={slot.key} slot={slot} editable={view.can_edit} onSaved={onSaved} onOpenLog={onOpenLog} />
          ))}
        </div>
      ) : null}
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
