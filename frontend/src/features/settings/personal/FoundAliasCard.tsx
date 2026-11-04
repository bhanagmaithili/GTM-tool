import { AtSign } from "lucide-react";
import { useState } from "react";

import type { InboxesOverview, InboxView } from "@/shared/api/generated/model";
import { addOutreachAlias } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/**
 * An alias the CRM found in the rep's Gmail (Rakesh, 4 Nov: "Alias auto-find"). It sends nothing and no warm-up runs until
 * its owner turns it on, the same "Use this alias" as picking it by hand.
 */
export function FoundAliasCard({ inbox, showOwner, onChange }: { inbox: InboxView; showOwner: boolean; onChange: (next: InboxesOverview) => void }) {
  const [busy, setBusy] = useState(false);
  const use = async () => {
    setBusy(true);
    try {
      onChange(await addOutreachAlias({ address: inbox.email }));
      toast.success("Alias turned on", { description: "Campaign email can go from it, within its ramp and cap." });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard
      tour="inbox-found"
      title={inbox.email}
      icon={<AtSign aria-hidden className="size-4 text-fg-muted" />}
      status={<Badge tone="info">Found in your Gmail</Badge>}
      description={[showOwner ? inbox.owner.name : null, "An alias of your mailbox on an outreach domain. Nothing goes from it until it's turned on."].filter(Boolean).join(" · ")}
      actions={
        inbox.can_change && !showOwner ? (
          <Button size="sm" variant="primary" disabled={busy} onClick={() => void use()}>
            Use this alias
          </Button>
        ) : null
      }
    />
  );
}
