import { useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useState } from "react";

import { getGetEmailDomainCheckQueryKey, switchEmailDomainCheck, useGetEmailDomainCheck } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Skeleton, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

/** Before an address is flagged as "at another company", an AI check looks at whether its domain is plausibly the same organisation: the switch and what it did lately. */
export function EmailDomainCheckCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const query = useGetEmailDomainCheck();
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="h-40" />;
  if (query.error || !query.data) return <ErrorState title="The AI check of email domains didn't load" />;
  const status = query.data;
  const editable = canEdit && status.can_edit;
  const flip = async (on: boolean) => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetEmailDomainCheckQueryKey(), await switchEmailDomainCheck({ on }));
      toast.success(on ? "The AI check of email domains is on" : "The AI check of email domains is off");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard
      title="AI check of email domains"
      icon={<ShieldCheck aria-hidden className="size-4 text-fg-muted" />}
      description={`An email on a domain that isn't the account's own is flagged as "at another company". With this on, an AI check first looks at whether the domain is plausibly the same organisation: an alias, an old or new brand, a parent or a subsidiary. It asks once for each company and domain, at most ${status.cap_per_hour} company and domain pairs an hour. A person's own choice and a bounce always win.`}
    >
      <SettingRow
        label="Check email domains with AI before flagging"
        description="Off until an admin turns it on. A domain it accepts shows on the account as Accepted by AI and can be removed there. Personal mail and another account's domain are never accepted. Turning it off brings every flag back as before."
      >
        <Switch checked={status.on} disabled={!editable || busy} label={status.on ? "On" : "Off"} onChange={(on) => void flip(on)} />
      </SettingRow>
      <SettingRow label="Status" description={status.note ?? undefined} stacked>
        <p className="text-sm text-fg" data-testid="domain-check-status">
          {status.checks_24h} checked in the last 24 hours · {status.accepted_24h} accepted · {status.flagged_24h} flagged
          {status.waiting_24h ? ` · ${status.waiting_24h} waiting for an answer` : ""}
        </p>
      </SettingRow>
    </SettingsCard>
  );
}
