import { useQueryClient } from "@tanstack/react-query";
import { Activity } from "lucide-react";

import { stateTone } from "@/features/engagement/states";
import type { EngagementThresholds } from "@/shared/api/generated/model";
import { getGetEngagementSettingsQueryKey, useGetEngagementSettings, useSaveEngagementSettings } from "@/shared/api/generated/settings/settings";
import { isApiError } from "@/shared/api/http";
import { Button, ErrorState, Input, Skeleton, Tag, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const FIELDS: { key: keyof EngagementThresholds; state: "waiting_on_us" | "engaged" | "cooling" | "chasing"; text: [string, string]; unit: string; min: number; max: number }[] = [
  { key: "reply_hours", state: "waiting_on_us", text: ["They reached out and nobody on our side has for", ""], unit: "hours", min: 1, max: 240 },
  { key: "engaged_days", state: "engaged", text: ["They responded in the last", "(or a meeting is booked)"], unit: "days", min: 1, max: 90 },
  { key: "cooling_days", state: "cooling", text: ["Their last response is older than that, up to", ""], unit: "days", min: 2, max: 365 },
  { key: "rep_days", state: "chasing", text: ["No response in that time, but we've reached out in the last", ""], unit: "days", min: 1, max: 90 },
];

/** When a deal, account or prospect reads as Waiting on us, Engaged, Cooling or Chasing: one rule for every screen. */
export function EngagementCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const settings = useGetEngagementSettings({ query: { staleTime: 30_000 } });
  const save = useSaveEngagementSettings();
  const { draft, patch, dirty, discard, commit } = useDraft<EngagementThresholds>(settings.data);

  if (settings.isError) {
    return (
      <ErrorState
        title="Couldn't load the engagement thresholds"
        action={
          <Button size="sm" onClick={() => void settings.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }
  if (!draft) return <Skeleton className="h-56" />;
  const backwards = draft.cooling_days <= draft.engaged_days;

  const onSave = async () => {
    try {
      const saved = await save.mutateAsync({ data: draft });
      commit(saved);
      queryClient.setQueryData(getGetEngagementSettingsQueryKey(), saved);
      // Every board, record and list that shows engagement reads the new numbers on its next load.
      await queryClient.invalidateQueries({
        predicate: (query) => ["/deals", "/engagement", "/my-day", "/analytics"].some((path) => String(query.queryKey[0]).includes(path)),
      });
      toast.success("Engagement thresholds saved", { description: "The board, deal, account and prospect pages use them now." });
    } catch (error) {
      toast.error("Couldn't save the thresholds", { description: isApiError(error) ? error.message : undefined });
    }
  };

  return (
    <SettingsCard
      title="Engagement"
      icon={<Activity aria-hidden className="size-4 text-fg-muted" />}
      description="How every deal, account and prospect reads its engagement, from our emails, calls, messages and meetings and theirs. Internal emails, bulk mail, notes and calls nobody picked up never count as them engaging."
      save={{ dirty, saving: save.isPending, onSave: () => void onSave(), onDiscard: discard, disabled: backwards, label: "Save thresholds" }}
      readOnlyNote={canEdit ? undefined : "Only admins can change the thresholds."}
    >
      <div className="flex flex-col gap-2.5 px-4 py-3 text-sm">
        {FIELDS.map((field) => {
          const tone = stateTone(field.state);
          return (
            <label key={field.key} className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="w-28 shrink-0">
                <Tag color={tone.color} dot>
                  {tone.label}
                </Tag>
              </span>
              <span className="text-fg-muted">{field.text[0]}</span>
              <Input
                type="number"
                aria-label={`${tone.label}: ${field.unit}`}
                min={field.min}
                max={field.max}
                value={draft[field.key]}
                disabled={!canEdit}
                onChange={(event) => {
                  const value = Math.round(Number(event.target.value));
                  if (Number.isFinite(value)) patch({ [field.key]: Math.min(field.max, Math.max(field.min, value)) });
                }}
                className="h-7 w-20 tabular-nums"
              />
              <span className="text-fg-muted">
                {field.unit}
                {field.text[1] ? ` ${field.text[1]}` : ""}
              </span>
            </label>
          );
        })}
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="w-28 shrink-0">
            <Tag color={stateTone("gone_quiet").color} dot>
              {stateTone("gone_quiet").label}
            </Tag>
          </span>
          <span className="text-fg-muted">Nothing from either side in that time.</span>
        </p>
        {backwards ? <p className="text-xs text-danger">Cooling has to run longer than Engaged.</p> : null}
      </div>
    </SettingsCard>
  );
}
