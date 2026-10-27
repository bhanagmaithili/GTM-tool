import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, FileText, RotateCcw } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import { setZippyPrompt, zippyPrompt } from "@/shared/api/legacySettings";
import { formatNumber } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const KEY = ["settings-zippy-prompt"];
// Zippy only runs a custom prompt that still has these; otherwise it quietly uses the built-in one.
const MARKERS = ["TASK CREATION", "create_task", "KNOWN COMPANY"];

/** The instructions every Zippy conversation starts from: read the built-in ones, or run your own. */
export function PromptSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const prompt = useQuery({ queryKey: KEY, queryFn: zippyPrompt });
  const { draft, setDraft, dirty, discard, commit } = useDraft<string>(prompt.data?.prompt);
  if (prompt.isLoading) return <Skeleton className="h-[32rem]" />;
  if (prompt.error || draft === undefined || !prompt.data) return <ErrorState title="Couldn't load Zippy's prompt" />;
  const missing = MARKERS.filter((marker) => !draft.includes(marker));
  const custom = !prompt.data.is_default;

  const store = async (text: string, done: string) => {
    try {
      const saved = await setZippyPrompt(text);
      queryClient.setQueryData(KEY, saved);
      commit(saved.prompt);
      toast.success(done);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the prompt");
    }
  };
  const reset = () => {
    if (window.confirm("Go back to the built-in prompt? Your version is deleted, and Zippy follows future improvements to the built-in one again."))
      void store("", "Zippy is on the built-in prompt");
  };

  return (
    <SettingsCard
      title="Zippy system prompt"
      icon={<FileText aria-hidden className="size-4 text-fg-muted" />}
      status={custom ? <Tag color="blue">Custom</Tag> : <Tag>Built-in</Tag>}
      description="Every Zippy conversation starts from these instructions. While you use the built-in prompt, improvements to it reach Zippy automatically; a custom one stays exactly as you saved it."
      actions={
        custom ? (
          <Button size="sm" variant="ghost" onClick={reset}>
            <RotateCcw /> Use the built-in prompt
          </Button>
        ) : undefined
      }
      save={{
        dirty,
        onSave: () => void store(draft, "Zippy uses your prompt from the next message"),
        onDiscard: discard,
        disabled: missing.length > 0,
        label: custom ? "Save prompt" : "Save as custom prompt",
      }}
    >
      {missing.length ? (
        <p className="flex items-start gap-2 px-4 py-2.5 text-sm text-warning">
          <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
          {`Zippy only runs a custom prompt that keeps the sections marked ${MARKERS.join(", ")}; without them it falls back to the built-in prompt. Missing: ${missing.join(", ")}.`}
        </p>
      ) : null}
      <div className="flex flex-col gap-1 px-4 py-3">
        <Textarea
          aria-label="Zippy system prompt"
          value={draft}
          rows={24}
          spellCheck={false}
          onChange={(event) => setDraft(event.target.value)}
          className="font-mono text-xs leading-relaxed"
        />
        <span className="self-end text-xs text-fg-subtle">{`${formatNumber(draft.length)} characters`}</span>
      </div>
    </SettingsCard>
  );
}
