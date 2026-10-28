import { Inbox, Plus } from "lucide-react";

import { useGetMyMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import { isApiError } from "@/shared/api/http";
import { personalConnectUrl } from "@/shared/api/legacyIntegrations";
import { formatRelative } from "@/shared/lib/format";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { mailboxState } from "./mailboxState";

async function connect() {
  try {
    window.location.href = (await personalConnectUrl()).url;
  } catch (error) {
    toast.error(isApiError(error) ? error.message : "Couldn't start the Google connection");
  }
}

/** Every mailbox I've connected. Email only reaches the CRM from these, so each one I send from belongs here. */
export function MyMailboxesCard() {
  const mine = useGetMyMailboxes();
  if (mine.isLoading) return <Skeleton className="h-32" />;
  const boxes = mine.data?.mailboxes ?? [];
  if (!boxes.length) return null;
  return (
    <SettingsCard
      title="Your mailboxes"
      icon={<Inbox aria-hidden className="size-4 text-fg-muted" />}
      description="Email reaches the CRM only from mailboxes connected here. Send from a second address (beaconli.com, say)? Connect that one too."
      actions={
        <Button size="sm" variant="secondary" onClick={() => void connect()}>
          <Plus /> Connect another mailbox
        </Button>
      }
    >
      {boxes.map((box) => {
        const state = mailboxState(box.state);
        return (
          <SettingRow
            key={box.id}
            label={box.primary ? `${box.address} (sends your CRM email)` : box.address}
            description={`${box.last_error && box.state !== "connected" ? box.last_error : state.hint} ${box.last_synced_at ? `Last synced ${formatRelative(box.last_synced_at)}.` : ""}`.trim()}
          >
            <Tag color={state.tone}>{state.label}</Tag>
          </SettingRow>
        );
      })}
    </SettingsCard>
  );
}
