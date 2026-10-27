import { Plus, Sparkles } from "lucide-react";
import { useState } from "react";

import type { ProspectOutreach } from "@/shared/api/generated/model";
import { addAiStep, deleteAiStep, generateAiSequence } from "@/shared/api/legacyOutreach";
import { formatRelative, humanize } from "@/shared/lib/format";
import { Button, Tag, toast, type TagColor } from "@/shared/ui";
import { AiStepCard } from "./AiStepCard";
import { CampaignPanel } from "./CampaignPanel";

const MAX_STEPS = 20;
const STATUS: Record<string, TagColor> = { draft: "gray", approved: "blue", launched: "green", paused: "amber", completed: "purple" };

interface Props {
  prospect: { id: string; email: string | null };
  outreach: ProspectOutreach;
  now: Date;
  onChanged: () => void;
}

/** The prospect's own AI-written sequence: review and edit every touch, then launch it in Instantly. */
export function AiSequenceCard({ prospect, outreach, now, onChanged }: Props) {
  const [busy, setBusy] = useState(false);
  const [approved, setApproved] = useState(false);
  const seq = outreach.ai_sequence;
  const launched = Boolean(seq?.instantly_campaign_id || seq?.launched_at);
  const editable = outreach.can_edit && !launched;

  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await action();
      toast.success(done);
      setApproved(false);
      onChanged();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };

  if (!seq) {
    return (
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed border-line p-4 text-sm">
        <Sparkles aria-hidden className="size-4 text-accent" />
        <span className="flex-1 text-fg-muted">
          {outreach.stop_reason ? `No AI sequence: ${outreach.stop_reason}.` : "Have AI draft a sequence for this prospect from their role, persona and account research."}
        </span>
        {outreach.can_edit && !outreach.stop_reason ? (
          <Button size="sm" variant="primary" loading={busy} onClick={() => void run(() => generateAiSequence(prospect.id), "Sequence drafted")}>
            <Sparkles /> Draft with AI
          </Button>
        ) : null}
      </div>
    );
  }

  const steps = seq.steps;
  const last = steps[steps.length - 1];
  const addStep = () =>
    run(
      () =>
        addAiStep(seq.id, {
          step_number: (last?.number ?? 0) + 1,
          channel: "email",
          subject: last?.subject ?? "",
          body: last?.body ?? "",
          delay_value: (last?.delay_value ?? 0) + 3,
          delay_unit: last?.delay_unit ?? "Days",
        }),
      "Step added",
    );

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Tag color={STATUS[seq.status] ?? "gray"}>{humanize(seq.status)}</Tag>
        {seq.persona ? <span className="text-fg-muted">For a {humanize(seq.persona).toLowerCase()}</span> : null}
        {seq.generated_at ? <span className="text-fg-subtle">Drafted {formatRelative(seq.generated_at, now)}</span> : null}
        {seq.launched_at ? <span className="text-fg-subtle">· launched {formatRelative(seq.launched_at, now)}</span> : null}
        <span className="flex-1" />
        {editable ? (
          <Button size="sm" variant="ghost" loading={busy} onClick={() => window.confirm("Redraft the whole sequence? Your edits are replaced.") && void run(() => generateAiSequence(prospect.id), "Sequence redrafted")}>
            <Sparkles /> Redraft
          </Button>
        ) : null}
      </div>
      <ol className="flex flex-col gap-2">
        {steps.map((step, index) => (
          <AiStepCard
            key={step.id ?? step.number}
            step={step}
            sequenceId={seq.id}
            minDay={index ? steps[index - 1].delay_value : 0}
            editable={editable}
            removable={steps.length > 1 && index === steps.length - 1}
            onSaved={() => {
              setApproved(false);
              onChanged();
            }}
            onRemove={() => step.id && void run(() => deleteAiStep(step.id as string), `Step ${step.number} removed`)}
          />
        ))}
      </ol>
      {editable && steps.length < MAX_STEPS && last?.id ? (
        <Button size="sm" variant="ghost" className="self-start" disabled={busy} onClick={() => void addStep()}>
          <Plus /> Add a step (day {last.delay_value + 3})
        </Button>
      ) : null}
      <CampaignPanel
        sequence={seq}
        prospectEmail={prospect.email}
        canEdit={outreach.can_edit}
        stopReason={outreach.stop_reason}
        approved={approved}
        onApprove={setApproved}
        onChanged={onChanged}
      />
    </div>
  );
}
