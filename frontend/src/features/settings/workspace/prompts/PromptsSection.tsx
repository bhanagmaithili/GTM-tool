import { useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useState } from "react";

import type { PromptsOverview, PromptView } from "@/shared/api/generated/model";
import { getGetPromptsQueryKey, resetPrompt, savePrompt, useGetPrompts } from "@/shared/api/generated/prompts/prompts";
import { isApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Badge, Button, Dialog, ErrorState, Skeleton, Textarea, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { PromptLibrary } from "./PromptLibrary";

const MAX_INSTRUCTIONS = 4000;
const MAX_SAMPLE = 2000;

interface Form {
  instructions: string;
  samples: string[];
}

const formOf = (prompt: PromptView): Form => ({ instructions: prompt.instructions, samples: prompt.samples });

function PromptCard({ prompt, editable, maxSamples, onChange }: { prompt: PromptView; editable: boolean; maxSamples: number; onChange: (next: PromptsOverview) => void }) {
  const { draft, patch, dirty, discard, commit } = useDraft<Form>(formOf(prompt));
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  if (!draft) return null;
  const applied = (next: PromptsOverview) => {
    const mine = next.prompts.find((item) => item.key === prompt.key);
    if (mine) commit(formOf(mine));
    onChange(next);
  };
  const act = async (work: () => Promise<PromptsOverview>, done: string) => {
    setSaving(true);
    try {
      applied(await work());
      toast.success(done);
      setResetting(false);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
    } finally {
      setSaving(false);
    }
  };
  const setSample = (index: number, value: string) => patch({ samples: draft.samples.map((sample, at) => (at === index ? value : sample)) });
  const changed = prompt.updated_at ? `Last changed${prompt.updated_by ? ` by ${prompt.updated_by.name}` : ""} on ${formatDate(prompt.updated_at)}.` : undefined;
  return (
    <SettingsCard
      title={prompt.label}
      description={prompt.description}
      status={prompt.edited ? <Badge tone="info">Edited</Badge> : null}
      actions={
        editable && prompt.edited ? (
          <Button size="sm" variant="ghost" onClick={() => setResetting(true)}>
            Reset to default
          </Button>
        ) : null
      }
      readOnlyNote={changed}
      save={editable ? { dirty, saving, onSave: () => void act(() => savePrompt(prompt.key, draft), "Prompt saved"), onDiscard: discard, disabled: !draft.instructions.trim() } : undefined}
    >
      <SettingRow label="Instructions" description="Say it the way you'd brief a new rep." stacked>
        <Textarea aria-label={`${prompt.label} instructions`} rows={5} maxLength={MAX_INSTRUCTIONS} value={draft.instructions} disabled={!editable} onChange={(event) => patch({ instructions: event.target.value })} />
      </SettingRow>
      {prompt.key === "voice" ? null : (
        <SettingRow label="Samples" description={`Up to ${maxSamples} real messages you like, to learn the tone and shape from. They aren't copied.`} stacked>
          <div className="flex flex-col gap-2">
            {draft.samples.map((sample, index) => (
              <div key={index} className="flex items-start gap-2">
                <Textarea aria-label={`${prompt.label} sample ${index + 1}`} rows={4} maxLength={MAX_SAMPLE} value={sample} disabled={!editable} onChange={(event) => setSample(index, event.target.value)} className="min-w-0 flex-1" />
                {editable ? (
                  <Button size="sm" variant="ghost" aria-label={`Remove sample ${index + 1}`} onClick={() => patch({ samples: draft.samples.filter((_, at) => at !== index) })}>
                    <X aria-hidden className="size-3.5" />
                  </Button>
                ) : null}
              </div>
            ))}
            {!draft.samples.length && !editable ? <p className="text-sm text-fg-muted">None yet.</p> : null}
            {editable && draft.samples.length < maxSamples ? (
              <div>
                <Button size="sm" onClick={() => patch({ samples: [...draft.samples, ""] })}>
                  <Plus aria-hidden className="size-3.5" /> Add a sample
                </Button>
              </div>
            ) : null}
          </div>
        </SettingRow>
      )}
      <Dialog
        open={resetting}
        onOpenChange={(open) => !open && setResetting(false)}
        title={`Reset ${prompt.label}?`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setResetting(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={saving} onClick={() => void act(() => resetPrompt(prompt.key), "Back to the default")}>
              {saving ? "Resetting…" : "Reset"}
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">Your instructions and samples for this one go, and it goes back to how it started.</p>
      </Dialog>
    </SettingsCard>
  );
}

/** How the team's text gets written: what Studio's drafter and Zippy both work from. */
export function PromptsSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetPrompts();
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data) return <ErrorState title="Prompts didn't load" />;
  const { prompts, max_samples: maxSamples, can_edit: canChange } = query.data;
  const editable = canEdit && canChange;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-fg-muted">
        Campaign drafts and Zippy both write from these. A draft follows Voice and tone, then the prompt for its kind of text, then its campaign's own prompt and step, and it learns from what each rep has changed in their own drafts. A rep reviews every campaign draft before it goes.
      </p>
      {editable ? null : <p className="text-sm text-fg-muted">Only someone who manages sequences can change these.</p>}
      {prompts.map((prompt) => (
        <PromptCard key={prompt.key} prompt={prompt} editable={editable} maxSamples={maxSamples} onChange={(next) => queryClient.setQueryData(getGetPromptsQueryKey(), next)} />
      ))}
      <h2 className="mt-2 text-sm font-semibold text-fg">Every prompt, with its versions</h2>
      <PromptLibrary canEdit={canEdit} />
    </div>
  );
}
