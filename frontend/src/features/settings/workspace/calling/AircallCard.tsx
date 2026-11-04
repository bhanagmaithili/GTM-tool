import { PlugZap } from "lucide-react";
import { useState } from "react";

import { checkAircall, connectAircall, disconnectAircall } from "@/shared/api/generated/calling/calling";
import type { AircallCheck, CallingSettings } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, Input, Tag, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

interface Props {
  view: CallingSettings;
  onChecked: (check: AircallCheck) => void;
  onChanged: () => void;
}

/** The Aircall connection: entered here only, sealed, and never shown again (spec 54.2). */
export function AircallCard({ view, onChecked, onChanged }: Props) {
  const [form, setForm] = useState({ api_id: "", api_token: "", webhook_token: "" });
  const [busy, setBusy] = useState(false);
  const { aircall } = view;

  const run = async (work: () => Promise<AircallCheck | void>, failed: string) => {
    setBusy(true);
    try {
      const check = await work();
      if (check) {
        onChecked(check);
        (check.ok ? toast.success : toast.error)(check.detail);
      }
      onChanged();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : failed);
    } finally {
      setBusy(false);
    }
  };

  const connect = () =>
    run(async () => {
      const check = await connectAircall({ api_id: form.api_id, api_token: form.api_token, webhook_token: form.webhook_token || null });
      setForm({ api_id: "", api_token: "", webhook_token: "" });
      return check;
    }, "Aircall didn't connect");

  return (
    <SettingsCard
      title="Aircall connection"
      icon={<PlugZap aria-hidden className="size-4" />}
      description="Entered here only and kept sealed. Nobody, you included, can read them back."
      tour="calling-aircall"
      status={aircall.connected ? <Tag color="green">{aircall.source === "environment" ? "Connected (old settings)" : "Connected"}</Tag> : <Tag>Not connected</Tag>}
      actions={
        view.can_edit && aircall.connected ? (
          <>
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void run(() => checkAircall(), "The test didn't run")}>
              Test
            </Button>
            {aircall.source === "settings" ? (
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => disconnectAircall(), "It didn't disconnect")}>
                Disconnect
              </Button>
            ) : null}
          </>
        ) : null
      }
    >
      {aircall.source === "environment" ? (
        <p className="px-4 py-3 text-xs text-fg-muted">Using the credentials from the previous CRM version until you enter them here.</p>
      ) : aircall.connected_at ? (
        <p className="px-4 py-3 text-xs text-fg-muted">Connected {formatRelative(aircall.connected_at)}.</p>
      ) : null}
      {view.can_edit ? (
        <SettingRow label={aircall.source === "settings" ? "Replace the credentials" : "Connect Aircall"} description="From Aircall's dashboard: Integrations › API Keys, and the webhook's token." stacked>
          <div className="grid gap-2 sm:grid-cols-3">
            <Input aria-label="API ID" placeholder="API ID" autoComplete="off" value={form.api_id} onChange={(event) => setForm({ ...form, api_id: event.target.value })} />
            <Input aria-label="API token" placeholder="API token" type="password" autoComplete="new-password" value={form.api_token} onChange={(event) => setForm({ ...form, api_token: event.target.value })} />
            <Input aria-label="Webhook token" placeholder="Webhook token (optional)" type="password" autoComplete="new-password" value={form.webhook_token} onChange={(event) => setForm({ ...form, webhook_token: event.target.value })} />
          </div>
          <div>
            <Button size="sm" variant="primary" disabled={busy || !form.api_id.trim() || !form.api_token.trim()} onClick={() => void connect()}>
              Connect and test
            </Button>
          </div>
        </SettingRow>
      ) : null}
    </SettingsCard>
  );
}
