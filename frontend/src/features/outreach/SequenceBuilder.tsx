import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { getGetSequenceQueryKey, getListSequencesQueryKey } from "@/shared/api/generated/outreach/outreach";
import type { SequenceDetail } from "@/shared/api/generated/model";
import { createSequence, listInstantlyCampaigns, updateSequence, type SequenceStepDraft } from "@/shared/api/legacyOutreach";
import { Button, Dialog, Field, Input, Segmented, Select, toast } from "@/shared/ui";
import { describeDelay, sequenceProblem, splitDelay, toMinutes, type DelayUnit } from "./sequenceLabels";

interface DraftStep extends SequenceStepDraft {
  key: string;
}

const DAY = 1440;
let nextKey = 0;
const keyed = (step: SequenceStepDraft): DraftStep => ({ ...step, key: `step-${(nextKey += 1)}` });
const newStep = (first: boolean): DraftStep => keyed({ type: "email", delay_minutes: first ? 0 : DAY, send_via: "personal", instantly_campaign_id: null, linkedin_category: null });

interface Props {
  sequence: SequenceDetail | null;
  onClose: () => void;
}

/** Build or change a sequence: each step a channel and a wait, in order. */
export function SequenceBuilder({ sequence, onClose }: Props) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(sequence?.name ?? "");
  const [shared, setShared] = useState(sequence?.shared ?? true);
  const [steps, setSteps] = useState<DraftStep[]>(() => (sequence?.steps.length ? sequence.steps.map((step) => keyed(step as SequenceStepDraft)) : [newStep(true)]));
  const [saving, setSaving] = useState(false);
  const [tried, setTried] = useState(false);
  const needsCampaigns = steps.some((step) => step.type === "email" && step.send_via === "instantly");
  const campaigns = useQuery({ queryKey: ["instantly-campaigns"], queryFn: listInstantlyCampaigns, enabled: needsCampaigns, staleTime: 5 * 60_000 });
  const problem = sequenceProblem(name, steps);

  const change = (key: string, patch: Partial<SequenceStepDraft>) => setSteps((current) => current.map((step) => (step.key === key ? { ...step, ...patch } : step)));
  const move = (index: number, by: number) =>
    setSteps((current) => {
      const copy = [...current];
      const [step] = copy.splice(index, 1);
      copy.splice(index + by, 0, step);
      return copy;
    });

  const save = async () => {
    setTried(true);
    if (problem) return;
    setSaving(true);
    const payload = {
      name: name.trim(),
      shared,
      steps: steps.map(({ type, delay_minutes, send_via, instantly_campaign_id, linkedin_category }) => ({
        type,
        delay_minutes,
        send_via: type === "email" ? (send_via ?? "personal") : null,
        instantly_campaign_id: type === "email" && send_via === "instantly" ? instantly_campaign_id : null,
        linkedin_category: type === "linkedin" ? linkedin_category : null,
      })),
    };
    try {
      if (sequence) await updateSequence(sequence.id, payload);
      else await createSequence(payload);
      void queryClient.invalidateQueries({ queryKey: getListSequencesQueryKey() });
      if (sequence) void queryClient.invalidateQueries({ queryKey: getGetSequenceQueryKey(sequence.id) });
      toast.success(sequence ? "Sequence saved" : "Sequence created");
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The sequence didn't save");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open
      side="right"
      className="w-[min(40rem,100vw)]"
      onOpenChange={(open) => !open && onClose()}
      title={sequence ? `Edit ${sequence.name}` : "New sequence"}
      description="Each step lands in the rep's Tasks when it's due. Calls, LinkedIn touches and your own emails are logged from the task; Instantly steps send themselves."
      footer={
        <>
          {tried && problem ? <span className="mr-auto self-center text-sm text-danger">{problem}</span> : null}
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>
            {sequence ? "Save" : "Create sequence"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <Field label="Name">
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Enterprise cold outreach" autoFocus />
        </Field>
        <Segmented
          label="Who can use it"
          value={shared ? "team" : "private"}
          onChange={(value) => setShared(value === "team")}
          options={[
            { value: "team", label: "The whole team" },
            { value: "private", label: "Only me" },
          ]}
          className="self-start"
        />
        <ol className="flex flex-col gap-2">
          {steps.map((step, index) => {
            const delay = splitDelay(step.delay_minutes);
            return (
              <li key={step.key} className="flex flex-col gap-2 rounded-lg border border-line p-3">
                <div className="flex items-center gap-1.5">
                  <span className="text-sm font-medium text-fg">Step {index + 1}</span>
                  <span className="text-xs text-fg-muted">{index === 0 ? "after enrolling" : "after the step before"}: {describeDelay(step.delay_minutes)}</span>
                  <span className="flex-1" />
                  <Button size="icon" variant="ghost" aria-label="Move up" disabled={index === 0} onClick={() => move(index, -1)}>
                    <ArrowUp />
                  </Button>
                  <Button size="icon" variant="ghost" aria-label="Move down" disabled={index === steps.length - 1} onClick={() => move(index, 1)}>
                    <ArrowDown />
                  </Button>
                  <Button size="icon" variant="ghost" aria-label={`Remove step ${index + 1}`} disabled={steps.length === 1} onClick={() => setSteps((current) => current.filter((s) => s.key !== step.key))}>
                    <Trash2 />
                  </Button>
                </div>
                <div className="grid gap-2 sm:grid-cols-[8rem_5rem_7rem_1fr]">
                  <Select aria-label="Channel" value={step.type} onChange={(event) => change(step.key, { type: event.target.value as SequenceStepDraft["type"], linkedin_category: event.target.value === "linkedin" ? (step.linkedin_category ?? "dm") : null })}>
                    <option value="email">Email</option>
                    <option value="call">Call</option>
                    <option value="linkedin">LinkedIn</option>
                  </Select>
                  <Input aria-label="Wait" type="number" min={0} value={delay.amount} onChange={(event) => change(step.key, { delay_minutes: toMinutes(Number(event.target.value) || 0, delay.unit) })} />
                  <Select aria-label="Wait unit" value={delay.unit} onChange={(event) => change(step.key, { delay_minutes: toMinutes(delay.amount, event.target.value as DelayUnit) })}>
                    <option value="days">days</option>
                    <option value="hours">hours</option>
                    <option value="minutes">minutes</option>
                  </Select>
                  {step.type === "email" ? (
                    <Select aria-label="Sent by" value={step.send_via ?? "personal"} onChange={(event) => change(step.key, { send_via: event.target.value as "personal" | "instantly" })}>
                      <option value="personal">You send it</option>
                      <option value="instantly">Instantly sends it</option>
                    </Select>
                  ) : step.type === "linkedin" ? (
                    <Select aria-label="LinkedIn touch" value={step.linkedin_category ?? "dm"} onChange={(event) => change(step.key, { linkedin_category: event.target.value as "dm" | "follow_up" | "inmail" })}>
                      <option value="dm">Connection request / DM</option>
                      <option value="follow_up">Follow-up message</option>
                      <option value="inmail">InMail</option>
                    </Select>
                  ) : (
                    <span className="self-center text-sm text-fg-muted">Logged from the call screen</span>
                  )}
                </div>
                {step.type === "email" && step.send_via === "instantly" ? (
                  <Select aria-label="Instantly campaign" value={step.instantly_campaign_id ?? ""} onChange={(event) => change(step.key, { instantly_campaign_id: event.target.value || null })}>
                    <option value="">{campaigns.isLoading ? "Loading Instantly campaigns…" : campaigns.error ? "Instantly didn't answer; try again later" : "Pick the campaign…"}</option>
                    {campaigns.data?.campaigns.map((campaign) => (
                      <option key={campaign.id} value={campaign.id}>
                        {campaign.name}
                      </option>
                    ))}
                  </Select>
                ) : null}
              </li>
            );
          })}
        </ol>
        <Button variant="ghost" className="self-start" onClick={() => setSteps((current) => [...current, newStep(false)])}>
          <Plus /> Add a step
        </Button>
      </div>
    </Dialog>
  );
}
