import { useRoutingSetting } from "@/features/events/during/api";
import { Switch, toast } from "@/shared/ui";
import { SettingRow } from "@/features/settings/ui/SettingsCard";

/** The one switch for event leads: off = normal rotation, on = the account's owner gets the lead. Ships off. */
export function OwnerRouting({ editable }: { editable: boolean }) {
  const { query, save } = useRoutingSetting();
  const on = query.data?.owner_routing_on ?? false;
  return (
    <SettingRow label="Send event leads to the account owner" description="Off: leads captured at an event follow the usual rotation. On: a lead from a company we already work goes to that account's owner.">
      <Switch checked={on} disabled={!editable || query.isLoading || save.isPending} label={on ? "On" : "Off"} onChange={(next) => save.mutate(next, { onError: () => toast.error("Couldn't change the routing") })} />
    </SettingRow>
  );
}
