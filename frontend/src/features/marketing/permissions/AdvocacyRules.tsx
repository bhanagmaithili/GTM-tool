import { useQueryClient } from "@tanstack/react-query";

import { getGetAdvocacySettingsQueryKey, useChangeAdvocacySettings, useGetAdvocacySettings } from "@/shared/api/generated/advocacy/advocacy";
import { useMe } from "@/shared/session/me";
import { toast } from "@/shared/ui";

/** The rule an admin owns here: whether a case study needs its sign-off on file before it can be approved. Everyone sees it; admins change it. */
export function AdvocacyRules() {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const settings = useGetAdvocacySettings({ query: { staleTime: 60_000 } });
  const change = useChangeAdvocacySettings();
  if (!settings.data) return null;
  const on = settings.data.case_study_needs_signoff;
  const admin = Boolean(me?.is_admin) && !me?.view_only;

  const flip = async (next: boolean) => {
    try {
      await change.mutateAsync({ data: { case_study_needs_signoff: next } });
      toast.success(next ? "Case studies now need a sign-off" : "Case studies no longer need a sign-off");
      await queryClient.invalidateQueries({ queryKey: getGetAdvocacySettingsQueryKey() });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface px-4 py-3 text-sm">
      <span className="min-w-0 flex-1">{on ? "A case study can't be approved until the customer's sign-off is on file." : "Case studies can be approved without a sign-off on file."}</span>
      {admin ? (
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={on} disabled={change.isPending} onChange={(event) => void flip(event.target.checked)} />
          Case studies need a sign-off
        </label>
      ) : null}
    </div>
  );
}
