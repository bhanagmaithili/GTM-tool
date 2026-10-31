import { useQueryClient } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useState } from "react";

import { getGetProspectingBackfillQueryKey, startProspectingBackfill, useGetProspectingBackfill } from "@/shared/api/generated/sourcing/sourcing";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/** The one-off run for accounts that were already here before prospecting began (spec 20.2). */
export function ProspectingCard({ editable }: { editable: boolean }) {
  const queryClient = useQueryClient();
  const query = useGetProspectingBackfill({ query: { enabled: editable } });
  const [confirming, setConfirming] = useState(false);
  const [saving, setSaving] = useState(false);
  if (!editable) return null;
  const count = query.data?.accounts ?? 0;
  const connected = query.data?.connected ?? false;
  const hours = Math.ceil(count / 20);
  const howLong = count < 20 ? `${count * 3} minutes` : `${hours} ${hours === 1 ? "hour" : "hours"}`;
  const start = async () => {
    setSaving(true);
    try {
      const result = await startProspectingBackfill();
      toast.success(`${formatNumber(result.queued)} accounts lined up, at 20 an hour`);
      setConfirming(false);
      await queryClient.invalidateQueries({ queryKey: getGetProspectingBackfillQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start that");
    } finally {
      setSaving(false);
    }
  };
  return (
    <SettingsCard
      title="Prospecting"
      icon={<Users aria-hidden className="size-4 text-fg-muted" />}
      description={connected ? "Accounts get contacts as they enter the backlog. This reaches the ones already here." : "Set the prospecting slot's Studio ID above, and accounts get contacts as they enter the backlog."}
      actions={
        <Button size="sm" disabled={!connected || !count} onClick={() => setConfirming(true)}>
          Prospect {formatNumber(count)} {count === 1 ? "account" : "accounts"}
        </Button>
      }
    >
      <Dialog
        open={confirming}
        onOpenChange={(open) => !open && setConfirming(false)}
        title="Prospect existing accounts?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={saving} onClick={start}>
              {saving ? "Starting…" : "Start"}
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">
          {formatNumber(count)} backlog and assigned accounts have fewer than 3 ready contacts. They run at 20 an hour, so this takes about {howLong}, and each one spends Studio credits.
        </p>
      </Dialog>
    </SettingsCard>
  );
}
