import { Hash, Plus } from "lucide-react";
import { useEffect, useState } from "react";

import type { NotificationsOverview, SpaceView } from "@/shared/api/generated/model";
import { addChatSpace, deleteChatSpace, saveChatSpace, testChatSpace } from "@/shared/api/generated/notifications/notifications";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Dialog, Field, Input, Switch, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const PARTNERSHIP_LEADS = "partnership_leads";
// Until the generated client is regenerated from the backend's OpenAPI: the Partnership leads space's 24-hour alert tags.
type WithLateAlert = SpaceView & { late_alert_emails?: string[] };
const emailsOf = (text: string) => text.split(/[\s,;]+/).map((part) => part.trim()).filter(Boolean);

function SpaceDialog({ open, space, onClose, onSaved }: { open: boolean; space: SpaceView | null; onClose: () => void; onSaved: (next: NotificationsOverview) => void }) {
  const [name, setName] = useState("");
  const [webhook, setWebhook] = useState("");
  const [saving, setSaving] = useState(false);
  const [tagged, setTagged] = useState("");
  const alertsLate = space?.key === PARTNERSHIP_LEADS;
  useEffect(() => {
    if (open) {
      setName(space?.name ?? "");
      setWebhook("");
      setTagged(((space as WithLateAlert | null)?.late_alert_emails ?? []).join(", "));
    }
  }, [open, space]);
  const save = async () => {
    setSaving(true);
    const body = { name: name.trim(), enabled: space?.enabled ?? true, webhook_url: webhook.trim() || null, ...(alertsLate ? { late_alert_emails: emailsOf(tagged) } : {}) };
    try {
      onSaved(space ? await saveChatSpace(space.id, body) : await addChatSpace(body));
      toast.success("Chat space saved");
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the space");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={space ? `Edit ${space.name}` : "Add a chat space"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={saving || !name.trim()} onClick={save}>
            {saving ? "Saving…" : "Save"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Name">
          <Input value={name} maxLength={200} onChange={(event) => setName(event.target.value)} />
        </Field>
        <Field label="Incoming webhook" hint={space?.has_webhook ? "Saved, and never shown again. Paste a new one to replace it." : "From the space: Apps & integrations → Webhooks. It starts with https://chat.googleapis.com/v1/spaces/."}>
          <Input type="password" autoComplete="off" value={webhook} maxLength={1000} onChange={(event) => setWebhook(event.target.value)} />
        </Field>
        {alertsLate ? (
          <Field label="People tagged in the 24-hour alert" hint="Their work emails, separated by commas. Left empty, the alert tags the partner SDR and the partner reviewers.">
            <Input value={tagged} maxLength={600} placeholder="name@company.com, name@company.com" onChange={(event) => setTagged(event.target.value)} />
          </Field>
        ) : null}
      </div>
    </Dialog>
  );
}

function status(space: SpaceView) {
  if (!space.has_webhook) return <Badge tone="warning">No webhook</Badge>;
  if (space.uses_server_webhook) return <Badge tone="info">Using the server's webhook</Badge>;
  return <Badge tone="success">Connected</Badge>;
}

/** Where chat goes. A webhook is a secret, so it goes in and never comes back out. */
export function ChatSpacesCard({ view, editable, onSaved }: { view: NotificationsOverview; editable: boolean; onSaved: (next: NotificationsOverview) => void }) {
  const [editing, setEditing] = useState<{ open: boolean; space: SpaceView | null }>({ open: false, space: null });
  const [busy, setBusy] = useState<string | null>(null);
  const act = async (id: string, work: () => Promise<void>, fallback: string) => {
    setBusy(id);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(null);
    }
  };
  return (
    <SettingsCard
      title="Chat spaces"
      icon={<Hash aria-hidden className="size-4 text-fg-muted" />}
      description="Google Chat spaces the CRM can post to."
      actions={
        editable ? (
          <Button size="sm" onClick={() => setEditing({ open: true, space: null })}>
            <Plus aria-hidden className="size-3.5" /> Add space
          </Button>
        ) : null
      }
    >
      {view.spaces.map((space) => (
        <div key={space.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2 text-sm">
            <span className="font-medium break-words text-fg">{space.name}</span>
            {status(space)}
            {space.has_webhook && !space.allowed_here ? <Badge tone="neutral">Not allowed here</Badge> : null}
          </div>
          <div className="flex flex-wrap items-center gap-1">
            <Switch
              checked={space.enabled}
              disabled={!editable || busy === space.id}
              label={`${space.name} is ${space.enabled ? "on" : "off"}`}
              onChange={(enabled) => void act(space.id, async () => onSaved(await saveChatSpace(space.id, { name: space.name, enabled, webhook_url: null })), "Couldn't change the space")}
            />
            <Button
              size="sm"
              variant="ghost"
              disabled={busy === space.id || !space.has_webhook || !editable}
              onClick={() =>
                void act(
                  space.id,
                  async () => {
                    const result = await testChatSpace(space.id);
                    if (result.ok) toast.success(result.detail);
                    else toast.error(result.detail);
                  },
                  "Couldn't send the test",
                )
              }
            >
              Send test message
            </Button>
            {editable ? (
              <Button size="sm" variant="ghost" onClick={() => setEditing({ open: true, space })}>
                Edit
              </Button>
            ) : null}
            {editable && !space.key ? (
              <Button size="sm" variant="ghost" disabled={busy === space.id} onClick={() => void act(space.id, async () => onSaved(await deleteChatSpace(space.id)), "Couldn't delete the space")}>
                Delete
              </Button>
            ) : null}
          </div>
        </div>
      ))}
      <SpaceDialog open={editing.open} space={editing.space} onClose={() => setEditing((current) => ({ ...current, open: false }))} onSaved={onSaved} />
    </SettingsCard>
  );
}
