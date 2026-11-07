import { useQueryClient } from "@tanstack/react-query";
import { PenLine } from "lucide-react";
import { useState } from "react";

import { getGetRepLearningQueryKey, getListRepStylesQueryKey, resetRepLearning, useGetRepLearning, useListRepStyles } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, ErrorState, Skeleton, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const KIND_LABELS: Record<string, string> = { email: "Email", deal_email: "Deal email", linkedin_message: "LinkedIn message", linkedin_connect: "LinkedIn connection note", all: "When they send" };
const STATE: Record<string, string> = { proposed: "Waiting for their OK", active: "In use", off: "Turned off" };

function OneRep({ userId, name }: { userId: string; name: string }) {
  const queryClient = useQueryClient();
  const params = { user_id: userId };
  const query = useGetRepLearning(params);
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="h-24" />;
  if (query.error || !query.data) return <ErrorState title={`${name}'s writing style didn't load`} />;
  const view = query.data;
  const reset = async () => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetRepLearningQueryKey(params), await resetRepLearning(params));
      void queryClient.invalidateQueries({ queryKey: getListRepStylesQueryKey() });
      toast.success(`Forgot what was learned about ${name}`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't do that");
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard
      tour="writing-styles-rep"
      title={name}
      icon={<PenLine aria-hidden className="size-4 text-fg-muted" />}
      description={`${view.edits_kept} of their edits kept. These are theirs to OK or turn off; you can see them and forget them all, not change them.`}
      actions={
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void reset()}>
          Forget it all
        </Button>
      }
    >
      {view.rules.length === 0 ? <p className="px-4 py-3 text-sm text-fg-muted">No rules yet.</p> : null}
      {view.rules.map((rule) => (
        <SettingRow key={rule.id} label={rule.text} description={`${KIND_LABELS[rule.message_type] ?? rule.message_type}. Seen in ${rule.evidence}. ${STATE[rule.status] ?? rule.status}.`}>
          <span />
        </SettingRow>
      ))}
    </SettingsCard>
  );
}

/** Admins: what the CRM has learned about each rep's writing, which is theirs to run. Only they decide what's used, but an admin can see it and reset it. */
export function WritingStylesSection(_props: SectionProps) {
  const query = useListRepStyles();
  const [open, setOpen] = useState<string | null>(null);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error || !query.data) return <ErrorState title="Writing styles didn't load" />;
  const reps = query.data;
  const chosen = reps.find((rep) => rep.user_id === open);
  return (
    <div className="flex flex-col gap-4" data-tour="writing-styles-page">
      <SettingsCard tour="writing-styles-list" title="Writing styles" description="Each rep's habits the CRM noticed, from how they edit and what they send. Rules wait for the rep's own OK before the agent is told. Per rep only, across Sales and Partnerships.">
        {reps.length === 0 ? <p className="px-4 py-3 text-sm text-fg-muted">Nothing learned yet.</p> : null}
        {reps.map((rep) => (
          <SettingRow key={rep.user_id} label={rep.name} description={`${rep.edits_kept} edits kept · ${rep.proposed} waiting for their OK · ${rep.active} in use · ${rep.off} off`}>
            <Button size="sm" variant={open === rep.user_id ? "primary" : "ghost"} onClick={() => setOpen(open === rep.user_id ? null : rep.user_id)}>
              {open === rep.user_id ? "Hide" : "See rules"}
            </Button>
          </SettingRow>
        ))}
      </SettingsCard>
      {chosen ? <OneRep userId={chosen.user_id} name={chosen.name} /> : null}
    </div>
  );
}
