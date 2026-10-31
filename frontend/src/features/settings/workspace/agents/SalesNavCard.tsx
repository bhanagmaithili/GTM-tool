import { useQueryClient } from "@tanstack/react-query";
import { Compass, RefreshCw } from "lucide-react";
import { useState } from "react";

import type { SalesNavOverview, SalesNavSettings } from "@/shared/api/generated/model";
import { fillSalesnavQueues, getGetSalesnavSettingsQueryKey, saveSalesnavSettings, useGetSalesnavSettings } from "@/shared/api/generated/watchtower/watchtower";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, ErrorState, Input, Skeleton, Switch, toast } from "@/shared/ui";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { SalesNavPeople } from "./SalesNavPeople";

/** Watchtower: the extension each AE runs on their own Sales Navigator, and the Signado listening beside it. */
export function SalesNavCard() {
  const queryClient = useQueryClient();
  const query = useGetSalesnavSettings();
  const { draft, patch, dirty, discard } = useDraft<SalesNavSettings>(query.data?.settings);
  const [saving, setSaving] = useState(false);
  const [filling, setFilling] = useState(false);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data || !draft) return <ErrorState title="The Sales Navigator extension didn't load" />;
  const view = query.data;
  const editable = view.can_edit;
  const onSaved = (next: SalesNavOverview) => queryClient.setQueryData(getGetSalesnavSettingsQueryKey(), next);
  const save = async () => {
    setSaving(true);
    try {
      onSaved(await saveSalesnavSettings({ ...draft, list_name: draft.list_name.trim() }));
      toast.success("Sales Navigator extension saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the extension's settings");
    } finally {
      setSaving(false);
    }
  };
  const fill = async () => {
    setFilling(true);
    try {
      const result = await fillSalesnavQueues();
      toast.success(`Lists refilled: ${result.queued} added, ${result.retried} to try again, ${result.removed} taken off`);
      await queryClient.invalidateQueries({ queryKey: getGetSalesnavSettingsQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't refill the lists");
    } finally {
      setFilling(false);
    }
  };
  return (
    <SettingsCard
      tour="watchtower-card"
      title="Sales Navigator extension"
      icon={<Compass aria-hidden className="size-4 text-fg-muted" />}
      description="Watchtower runs on each AE's own Sales Navigator when they press Sync. It saves key people to their list at a human pace and reads their newest alerts. It never messages, connects, likes or comments."
      actions={
        editable ? (
          <Button size="sm" disabled={filling} onClick={fill}>
            <RefreshCw aria-hidden className="size-3.5" /> Refill lists now
          </Button>
        ) : null
      }
      save={editable ? { dirty, saving, onSave: save, onDiscard: discard, disabled: draft.min_delay_s > draft.max_delay_s || !draft.list_name.trim() } : undefined}
    >
      <SettingRow label="Extension" description="Off stops saves and alerts for everyone at once.">
        <Switch checked={draft.enabled} disabled={!editable} label={draft.enabled ? "On" : "Off"} onChange={(enabled) => patch({ enabled })} />
      </SettingRow>
      <SettingRow label="Saves a day, per AE" description="The default, counted over the last 24 hours. Give someone their own number in the table below.">
        <NumberField label="Saves a day, per AE" value={draft.save_cap} min={1} max={100} disabled={!editable} onChange={(save_cap) => patch({ save_cap })} />
      </SettingRow>
      <SettingRow label="Alert pages to read" description="It stops sooner, at the last alert it has seen.">
        <NumberField label="Alert pages to read" value={draft.max_alert_pages} min={1} max={10} disabled={!editable} onChange={(max_alert_pages) => patch({ max_alert_pages })} />
      </SettingRow>
      <SettingRow label="Sales Navigator list">
        <Input aria-label="Sales Navigator list" value={draft.list_name} disabled={!editable} onChange={(event) => patch({ list_name: event.target.value })} className="w-full sm:w-56" />
      </SettingRow>
      <SettingRow label="Shortest wait between saves">
        <NumberField label="Shortest wait between saves" value={draft.min_delay_s} min={5} max={600} unit="seconds" disabled={!editable} onChange={(min_delay_s) => patch({ min_delay_s })} />
      </SettingRow>
      <SettingRow label="Longest wait between saves">
        <NumberField label="Longest wait between saves" value={draft.max_delay_s} min={5} max={600} unit="seconds" disabled={!editable} onChange={(max_delay_s) => patch({ max_delay_s })} />
      </SettingRow>
      <SettingRow label="Signado" description={view.signado_connected ? "Leads arrive by webhook as they happen." : "Set SIGNADO_WEBHOOK_SECRET on the server. Until then, the webhook refuses everything."}>
        {view.signado_connected ? <Badge tone="success">Connected</Badge> : <Badge tone="warning">Not connected</Badge>}
      </SettingRow>
      <SalesNavPeople view={view} onSaved={onSaved} />
    </SettingsCard>
  );
}
