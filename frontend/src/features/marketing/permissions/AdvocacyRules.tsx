import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  getGetAdvocacySettingsQueryKey,
  useChangeAdvocacySettings,
  useGetAdvocacySettings,
} from "@/shared/api/generated/advocacy/advocacy";
import { useMe } from "@/shared/session/me";
import { Button, Input, toast } from "@/shared/ui";

/** The rule an admin owns on each page: whether a case study needs its sign-off on file before it can be approved (Permissions), and the days between asks to one customer (Advocacy asks). Everyone sees it; admins change it. */
export function AdvocacyRules({ rule }: { rule: "signoff" | "cooldown" }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const settings = useGetAdvocacySettings({ query: { staleTime: 60_000 } });
  const change = useChangeAdvocacySettings();
  const [days, setDays] = useState<string | null>(null);
  if (!settings.data) return null;
  const cooldown = settings.data.ask_cooldown_days;
  const on = settings.data.case_study_needs_signoff;
  const admin = Boolean(me?.is_admin) && !me?.view_only;

  const save = async (
    data: { case_study_needs_signoff?: boolean; ask_cooldown_days?: number },
    done: string,
  ) => {
    try {
      await change.mutateAsync({ data });
      toast.success(done);
      setDays(null);
      await queryClient.invalidateQueries({
        queryKey: getGetAdvocacySettingsQueryKey(),
      });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  const typed = days === null ? undefined : Number(days);
  const valid =
    typed !== undefined &&
    Number.isInteger(typed) &&
    typed >= 0 &&
    typed <= 730 &&
    typed !== cooldown;

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border bg-surface px-4 py-3 text-sm">
      {rule === "signoff" ? (
        <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
          <span className="min-w-0 sm:flex-1">
            {on
              ? "A case study can't be approved until the customer's sign-off is on file."
              : "Case studies can be approved without a sign-off on file."}
          </span>
          {admin ? (
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                className="accent-brand"
                checked={on}
                disabled={change.isPending}
                onChange={(event) =>
                  void save(
                    { case_study_needs_signoff: event.target.checked },
                    event.target.checked
                      ? "Case studies now need a sign-off"
                      : "Case studies no longer need a sign-off",
                  )
                }
              />
              Case studies need a sign-off
            </label>
          ) : null}
        </div>
      ) : (
        <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
          <span className="min-w-0 sm:flex-1">
            {cooldown
              ? `A customer isn't asked again within ${cooldown} days of the last ask.`
              : "There is no wait between asks to one customer."}
          </span>
          {admin ? (
            <span className="flex items-center gap-2">
              <label htmlFor="ask-days">Days between asks</label>
              <Input
                id="ask-days"
                className="w-20"
                inputMode="numeric"
                value={days ?? String(cooldown)}
                onChange={(event) => setDays(event.target.value)}
              />
              <Button
                size="sm"
                disabled={!valid || change.isPending}
                onClick={() => void save({ ask_cooldown_days: typed }, "Saved")}
              >
                Save
              </Button>
            </span>
          ) : null}
        </div>
      )}
    </div>
  );
}
