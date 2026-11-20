import { useQueryClient } from "@tanstack/react-query";

import {
  getRecotapFeedStatusQueryKey,
  useRecotapFeedStatus,
  useSwitchRecotapFeed,
} from "@/shared/api/generated/marketing-tool-connections/marketing-tool-connections";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Badge, Button, Skeleton, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

/** Write Recotap's daily numbers and signals into the CRM. Off by default; marketing admins only. Reads only. */
export function RecotapFeedCard() {
  const queryClient = useQueryClient();
  const status = useRecotapFeedStatus();
  const flip = useSwitchRecotapFeed();
  if (status.isPending) return <Skeleton className="h-32" />;
  if (status.isError || !status.data) return null;
  const s = status.data;
  return (
    <SettingsCard
      title="Recotap: daily numbers and signals"
      status={s.enabled ? <Badge tone="success">On</Badge> : <Badge tone="neutral">Off</Badge>}
      description="After the daily Recotap pull the CRM already runs, write Recotap's numbers (accounts scored, Hot, Warm, engaged, average score) into the Control panel numbers, and, if marketing signals are on, one signal per account activity onto the account. Off by default: nothing is written. Nothing is ever sent to Recotap."
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm">{formatNumber(s.accounts_pulled)} Recotap accounts are in the CRM now.</p>
        <span className="flex gap-2">
          <Button
            size="sm"
            variant={s.enabled ? "secondary" : "primary"}
            disabled={flip.isPending}
            onClick={() =>
              flip.mutate(
                { data: { enabled: !s.enabled } },
                {
                  onSuccess: () => void queryClient.invalidateQueries({ queryKey: getRecotapFeedStatusQueryKey() }),
                  onError: (e) => toast.error(isApiError(e) ? e.message : "Couldn't change the switch."),
                },
              )
            }
          >
            {s.enabled ? "Turn off" : "Turn on"}
          </Button>
        </span>
        <p className="text-xs text-fg-muted">Turning it on starts writing seven numbers a day. Marketing signals have their own switch (Intent settings) and stay Off until that is turned on.</p>
      </div>
    </SettingsCard>
  );
}
