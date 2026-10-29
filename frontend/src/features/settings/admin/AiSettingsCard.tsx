import { useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";

import { getGetAiSettingsQueryKey, useGetAiSettings, useSaveAiSettings } from "@/shared/api/generated/assistant/assistant";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Button, ErrorState, Input, Skeleton, Textarea, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const MODELS: Record<string, string> = {
  "claude-sonnet-5-5": "Claude Sonnet 5.5",
  "claude-opus-5-5": "Claude Opus 5.5",
  "claude-haiku-5-5": "Claude Haiku 5.5",
  "claude-sonnet-4-6": "Claude Sonnet 4.6",
};

interface Draft {
  limit: string;
  context: string;
}

/** What admins set for Zippy: how much each person may spend a month, and what it knows about Beacon. */
export function AiSettingsCard() {
  const queryClient = useQueryClient();
  const settings = useGetAiSettings();
  const save = useSaveAiSettings();
  const s = settings.data;
  const { draft, patch, dirty, discard, commit } = useDraft<Draft>(s ? { limit: s.monthly_limit_usd?.toString() ?? "", context: s.company_context } : undefined);
  if (settings.isLoading) return <Skeleton className="h-72" />;
  if (settings.error || !s || !draft) return <ErrorState title="Couldn't load Zippy's settings" />;
  const limit = draft.limit.trim() === "" ? null : Number(draft.limit);
  const invalid = limit !== null && (!Number.isFinite(limit) || limit < 0);

  const onSave = async () => {
    try {
      const saved = await save.mutateAsync({ data: { monthly_limit_usd: limit, company_context: draft.context } });
      queryClient.setQueryData(getGetAiSettingsQueryKey(), saved);
      commit({ limit: saved.monthly_limit_usd?.toString() ?? "", context: saved.company_context });
      toast.success("Zippy's settings saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save");
    }
  };
  const p = s.prices;
  return (
    <SettingsCard
      title="Zippy"
      icon={<Sparkles aria-hidden className="size-4 text-fg-muted" />}
      description="Every answer runs on the workspace's Claude key, so it costs money. Answers are logged with their cost below; nothing runs in the background."
      save={{ dirty, saving: save.isPending, onSave: () => void onSave(), onDiscard: discard, disabled: invalid }}
    >
      <SettingRow
        label="Model"
        description={`${s.effort === "low" ? "Low" : s.effort} effort for questions; heavier jobs like meeting debriefs think harder. Changed with ZIPPY_MODEL on the server.`}
      >
        <span className="text-right text-sm text-fg">
          {MODELS[s.model] ?? s.model}
          <span className="block text-xs text-fg-muted">{`$${p.input} in · $${p.output} out · $${p.cache_read} cached, per million tokens`}</span>
        </span>
      </SettingRow>
      {s.workspace_limit_usd !== null && s.workspace_limit_usd !== undefined ? (
        <SettingRow
          label="Budget for everyone together"
          description="Set on the server (AI_WORKSPACE_LIMIT_USD). Once everyone's AI spend this month reaches it, nothing new starts until the 1st."
        >
          <span className="text-sm font-medium tabular-nums text-fg">{`$${s.workspace_limit_usd}`}</span>
        </SettingRow>
      ) : null}
      <SettingRow label="Monthly limit per person" description="When someone reaches it, Zippy stops answering them until next month. Leave empty for no limit.">
        <span className="inline-flex items-center gap-1.5">
          <span className="text-sm text-fg-muted">$</span>
          <Input
            type="number"
            aria-label="Monthly limit per person, USD"
            min={0}
            step="1"
            placeholder="No limit"
            value={draft.limit}
            onChange={(event) => patch({ limit: event.target.value })}
            className="h-8 w-28 tabular-nums"
          />
          {invalid ? <span className="text-xs text-danger">Use a positive amount</span> : null}
        </span>
      </SettingRow>
      <SettingRow
        stacked
        label="What Zippy knows about Beacon"
        description="The product, who we sell to, competitors, pricing guidance, tone. Zippy reads it before every answer, so keep it short and current."
      >
        <div className="flex flex-col gap-1.5">
          <Textarea
            aria-label="What Zippy knows about Beacon"
            rows={9}
            value={draft.context}
            placeholder={s.default_context}
            onChange={(event) => patch({ context: event.target.value })}
            className="text-sm"
          />
          <span className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
            {draft.context.trim() ? (
              <Button size="xs" variant="ghost" onClick={() => patch({ context: "" })}>
                Use the built-in text
              </Button>
            ) : (
              "Empty: Zippy uses the built-in text shown above."
            )}
            {s.updated_by && s.updated_at ? <span className="ml-auto">{`Last changed by ${s.updated_by.name} on ${formatDay(s.updated_at.slice(0, 10))}`}</span> : null}
          </span>
        </div>
      </SettingRow>
    </SettingsCard>
  );
}
