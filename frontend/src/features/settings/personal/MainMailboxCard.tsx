import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail } from "lucide-react";

import { gmailStatus, saveMainSignature, sendMainTestMail } from "@/shared/api/legacyWork";
import { Badge } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { SignatureEditor } from "./SignatureEditor";

/** The mailbox their own email goes from: the Email window, deal cycle drafts, and anyone on a live deal. */
export function MainMailboxCard() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ["gmail-status"], queryFn: gmailStatus, staleTime: 5 * 60_000 });
  const gmail = status.data;
  if (!gmail?.connected) return null;
  return (
    <SettingsCard tour="main-mailbox-card" title={gmail.email_address ?? "Your Gmail"} icon={<Mail aria-hidden className="size-4 text-fg-muted" />} status={<Badge tone="success">Main mailbox</Badge>}>
      <SettingRow label="Signature" description="Goes under everything from this address: the Email window, deal cycle drafts, and email to anyone on a live deal." stacked>
        <SignatureEditor
          label="Signature for your main mailbox"
          value={gmail.signature}
          canEdit
          onSave={async (signature) => {
            await saveMainSignature(signature);
            await queryClient.invalidateQueries({ queryKey: ["gmail-status"] });
          }}
          onTest={sendMainTestMail}
          testBlocked={gmail.has_send_scope ? null : "Your Gmail can't send yet. Reconnect it in Connections."}
        />
      </SettingRow>
    </SettingsCard>
  );
}
