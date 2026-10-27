import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquareText, Plus, Sparkles } from "lucide-react";
import { useRef } from "react";

import { isApiError } from "@/shared/api/http";
import { outreachContent, outreachTiming, setOutreachContent, setOutreachTiming, type OutreachContent, type OutreachTiming } from "@/shared/api/legacySettings";
import { Button, ErrorState, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";
import { OutreachStep, type StepDraft } from "./OutreachStep";

// The AI writes from at most ten step templates.
const MAX_STEPS = 10;

interface Playbook {
  general_prompt: string;
  linkedin_prompt: string;
  steps: StepDraft[];
}

function toPlaybook(content: OutreachContent | undefined, timing: OutreachTiming | undefined): Playbook | undefined {
  if (!content || !timing) return undefined;
  const steps = timing.steps.slice(0, MAX_STEPS).map((step, index) => {
    const template = content.step_templates[index];
    return {
      key: `step-${index}`,
      day: step.day,
      channel: step.channel,
      label: template?.label ?? "",
      goal: template?.goal ?? "",
      subject_hint: template?.subject_hint ?? "",
      prompt_hint: template?.prompt_hint ?? "",
      body_template: template?.body_template ?? "",
    };
  });
  return { general_prompt: content.general_prompt, linkedin_prompt: content.linkedin_prompt, steps };
}

/** The shared outreach playbook: the prompts every AI draft starts from, and each sequence step's timing and template. */
export function OutreachSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const content = useQuery({ queryKey: ["settings-outreach-content"], queryFn: outreachContent });
  const timing = useQuery({ queryKey: ["settings-outreach-timing"], queryFn: outreachTiming });
  const { draft, setDraft, patch, dirty, discard, commit } = useDraft<Playbook>(toPlaybook(content.data, timing.data));
  const counter = useRef(0);
  if (content.isLoading || timing.isLoading) return <Skeleton className="h-96" />;
  if (!draft || !timing.data) return <ErrorState title="Couldn't load the outreach playbook" />;
  const playbook = draft;
  const steps = playbook.steps;
  const outOfOrder = steps.some((step, index) => index > 0 && step.day < steps[index - 1].day);

  const setStep = (index: number, step: StepDraft) => patch({ steps: steps.map((current, i) => (i === index ? step : current)) });
  const add = () => {
    counter.current += 1;
    const last = steps[steps.length - 1];
    setDraft({
      ...playbook,
      steps: [...steps, { key: `new-${counter.current}`, day: (last?.day ?? 0) + 3, channel: "email", label: "", goal: "", subject_hint: "", prompt_hint: "", body_template: "" }],
    });
  };
  const onSave = async () => {
    const cadence = steps.map((step, index) => ({ step_number: index + 1, day: step.day, channel: step.channel }));
    const cadenceChanged = JSON.stringify(cadence) !== JSON.stringify(timing.data.steps.slice(0, MAX_STEPS));
    try {
      // Timing first: it decides how many steps there are and refreshes prospects whose sequence hasn't started.
      const savedTiming = cadenceChanged ? await setOutreachTiming(cadence) : timing.data;
      const savedContent = await setOutreachContent({
        general_prompt: playbook.general_prompt,
        linkedin_prompt: playbook.linkedin_prompt,
        step_templates: steps.map((step, index) => ({
          step_number: index + 1,
          channel: step.channel,
          label: step.label.trim() || `Step ${index + 1}`,
          goal: step.goal,
          subject_hint: step.subject_hint || null,
          prompt_hint: step.prompt_hint || null,
          body_template: step.body_template || null,
        })),
      });
      queryClient.setQueryData(["settings-outreach-timing"], savedTiming);
      queryClient.setQueryData(["settings-outreach-content"], savedContent);
      const next = toPlaybook(savedContent, savedTiming);
      if (next) commit(next);
      toast.success("Outreach playbook saved", {
        description: cadenceChanged ? "New drafts use it, and prospects whose sequence hasn't started follow the new timing." : "New drafts use it.",
      });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the playbook");
    }
  };
  const save = { dirty, onSave: () => void onSave(), onDiscard: discard, disabled: outOfOrder, label: "Save playbook" };

  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Prompts"
        icon={<Sparkles aria-hidden className="size-4 text-fg-muted" />}
        description="Shared by the whole team: every AI-written email and LinkedIn message starts from these. Anyone on the team can change them."
        save={save}
      >
        <SettingRow stacked label="For every message" description="Tone, call-to-action style, words to avoid, what Beacon does.">
          <Textarea aria-label="General prompt" rows={5} value={playbook.general_prompt} onChange={(event) => patch({ general_prompt: event.target.value })} className="text-sm" />
        </SettingRow>
        <SettingRow stacked label="Extra for LinkedIn" description="Added on top for LinkedIn messages and connection notes.">
          <Textarea
            aria-label="LinkedIn prompt"
            rows={3}
            value={playbook.linkedin_prompt}
            onChange={(event) => patch({ linkedin_prompt: event.target.value })}
            className="text-sm"
          />
        </SettingRow>
      </SettingsCard>
      <SettingsCard
        title="Sequence steps"
        icon={<MessageSquareText aria-hidden className="size-4 text-fg-muted" />}
        status={<Tag>{`${steps.length} step${steps.length === 1 ? "" : "s"} over ${steps[steps.length - 1]?.day ?? 0} days`}</Tag>}
        description="When each touch happens, counted in days from the sequence start, and what the AI writes for it. New sequences use this; ones already running keep their plan."
        save={save}
      >
        <ol className="flex flex-col divide-y divide-line-subtle">
          {steps.map((step, index) => (
            <OutreachStep
              key={step.key}
              step={step}
              index={index}
              after={index > 0 ? steps[index - 1].day : null}
              disabled={false}
              canRemove={steps.length > 1}
              onChange={(next) => setStep(index, next)}
              onRemove={() => patch({ steps: steps.filter((_, i) => i !== index) })}
            />
          ))}
        </ol>
        <div className="px-4 py-2.5">
          <Button size="sm" variant="ghost" onClick={add} disabled={steps.length >= MAX_STEPS}>
            <Plus /> {steps.length >= MAX_STEPS ? `Up to ${MAX_STEPS} steps` : "Add step"}
          </Button>
        </div>
      </SettingsCard>
    </div>
  );
}
