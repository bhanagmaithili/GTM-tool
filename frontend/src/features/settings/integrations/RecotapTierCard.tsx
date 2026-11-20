import { useQueryClient } from "@tanstack/react-query";

import {
  getRecotapTierStatusQueryKey,
  useRecotapTierStatus,
  useSwitchRecotapTier,
} from "@/shared/api/generated/marketing-tool-connections/marketing-tool-connections";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Badge, Button, Skeleton, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

/** Send each account's ABM tier to Recotap with the daily account push the CRM already makes. Off by default; marketing admins only. */
export function RecotapTierCard() {
  const queryClient = useQueryClient();
  const status = useRecotapTierStatus();
  const flip = useSwitchRecotapTier();
  if (status.isPending) return <Skeleton className="h-32" />;
  if (status.isError || !status.data) return null;
  const s = status.data;
  return (
    <SettingsCard
      title="Recotap: send the ABM tier"
      status={s.enabled ? <Badge tone="success">On</Badge> : <Badge tone="neutral">Off</Badge>}
      description="The CRM already sends every live account to Recotap each day. When this is On, an account that has an ABM tier also carries it (a Recotap field, or a tag if Recotap will not create the field). Off means the daily send is exactly what it was. Nothing else changes in Recotap."
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm">{formatNumber(s.accounts_with_tier)} accounts have a tier now.</p>
        <span className="flex gap-2">
          <Button
            size="sm"
            variant={s.enabled ? "secondary" : "primary"}
            disabled={flip.isPending}
            onClick={() =>
              flip.mutate(
                { data: { enabled: !s.enabled } },
                {
                  onSuccess: () => void queryClient.invalidateQueries({ queryKey: getRecotapTierStatusQueryKey() }),
                  onError: (e) => toast.error(isApiError(e) ? e.message : "Couldn't change the switch."),
                },
              )
            }
          >
            {s.enabled ? "Turn off" : "Turn on"}
          </Button>
        </span>
        <p className="text-xs text-fg-muted">Check what would be sent first with the dry run (python -m scripts.recotap_tier_dryrun). Turning it on is Rakesh's decision: first a dry run, then one account, then all.</p>
      </div>
    </SettingsCard>
  );
}
