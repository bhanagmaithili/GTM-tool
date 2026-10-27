import { useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus } from "lucide-react";
import { useState } from "react";

import { getListIntegrationKeysQueryKey, revokeIntegrationKey, useListIntegrationKeys } from "@/shared/api/generated/intake/intake";
import type { KeyRead } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, Dialog, Skeleton, Tag, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { NewKeyDialog } from "./NewKeyDialog";

const ENDPOINT = `${import.meta.env.VITE_API_URL || window.location.origin}/api/v2/intake/leads`;
const EXAMPLE = `POST ${ENDPOINT}
X-Beacon-Key: bk_…
{"email": "ada@acme.com", "name": "Ada Lovelace", "company": "Acme",
 "title": "VP Operations", "form": "Demo request", "external_id": "submission-123"}`;

/** Keys for the lead inbox API: the website form handler, a LinkedIn Lead Gen bridge (Zapier, Make or a Studio workflow). */
export function InboundKeysCard({ canEdit }: { canEdit: boolean }) {
  const now = useNow();
  const queryClient = useQueryClient();
  const keys = useListIntegrationKeys({ query: { enabled: canEdit } });
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<KeyRead | null>(null);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: getListIntegrationKeysQueryKey() });
  const live = (keys.data ?? []).filter((key) => !key.revoked_at);

  const revoke = async (key: KeyRead) => {
    await revokeIntegrationKey(key.id);
    toast.success(`${key.name} can't send any more`);
    setRevoking(null);
    refresh();
  };

  return (
    <SettingsCard
      title="Inbound leads"
      icon={<KeyRound aria-hidden className="size-4 text-fg-muted" />}
      status={canEdit ? <Tag>{`${live.length} active`}</Tag> : undefined}
      description="Website forms, LinkedIn lead forms and other senders post leads to the lead inbox with a key. Marketing accepts each one before it reaches the CRM."
      actions={
        canEdit ? (
          <Button size="sm" onClick={() => setCreating(true)}>
            <Plus /> New key
          </Button>
        ) : null
      }
      readOnlyNote={canEdit ? undefined : "Only admins manage sender keys."}
    >
      {canEdit ? (
        <>
          {keys.isLoading ? (
            <Skeleton className="m-4 h-16" />
          ) : (keys.data ?? []).length ? (
            <ul className="flex flex-col divide-y divide-line-subtle">
              {(keys.data ?? []).map((key) => (
                <li key={key.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
                  <span className="font-medium text-fg">{key.name}</span>
                  <Tag color="gray">{key.channel_label}</Tag>
                  <code className="font-mono text-xs text-fg-muted">{key.prefix}…</code>
                  <span className="text-xs text-fg-subtle">
                    {key.revoked_at ? "Revoked" : key.last_used_at ? `Last used ${formatRelative(key.last_used_at, now)}` : "Not used yet"}
                    {key.created_by ? ` · made by ${key.created_by.name}` : ""}
                  </span>
                  {!key.revoked_at ? (
                    <Button size="xs" variant="ghost" className="ml-auto text-danger" onClick={() => setRevoking(key)}>
                      Revoke
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-4 py-3 text-sm text-fg-muted">No senders yet. Make a key for the website form handler first.</p>
          )}
          <div className="flex flex-col gap-1 px-4 py-3">
            <p className="text-xs font-medium text-fg-muted">
              How a sender posts a lead (or {"{"}&quot;leads&quot;: [...]{"}"}, up to 100)
            </p>
            <pre className="overflow-x-auto rounded-md bg-surface-raised p-2 font-mono text-xs text-fg">{EXAMPLE}</pre>
          </div>
        </>
      ) : null}
      {creating ? <NewKeyDialog onClose={() => setCreating(false)} onCreated={refresh} /> : null}
      {revoking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setRevoking(null)}
          title={`Revoke ${revoking.name}'s key?`}
          description="It stops working at once; leads it already sent stay in the inbox."
          footer={
            <>
              <Button onClick={() => setRevoking(null)}>Cancel</Button>
              <Button variant="danger" onClick={() => void revoke(revoking)}>
                Revoke
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">The sender needs a new key to keep posting.</p>
        </Dialog>
      ) : null}
    </SettingsCard>
  );
}
