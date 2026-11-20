import { useQueryClient } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { useState } from "react";

import { getGetLeadAutomationQueryKey, saveLeadAutomation, useGetLeadAutomation } from "@/shared/api/generated/intake/intake";
import type { AutomationChange as GeneratedChange, AutomationView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Input, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

// The partnership switches (R24 part B) until the generated client is regenerated from the backend's OpenAPI.
type AutomationChange = GeneratedChange & { partner_route_on?: boolean; partner_alert_on?: boolean };
type PartnerSwitches = { partner_route_on?: boolean; partner_alert_on?: boolean };

/** The lead automation switches (admins). Every one is off until an admin turns it on, and each needs its Studio agent set up first. */
export function LeadAutomationCard() {
  const queryClient = useQueryClient();
  const query = useGetLeadAutomation({ query: { retry: false } });
  const [busy, setBusy] = useState(false);
  const view = query.data as (AutomationView & PartnerSwitches) | undefined;
  if (!view) return null;
  const change = async (body: AutomationChange) => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetLeadAutomationQueryKey(), await saveLeadAutomation(body));
      toast.success("Saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard
      title="Lead automation"
      icon={<Bot aria-hidden className="size-4 text-fg-muted" />}
      description="New marketing leads can be qualified as they arrive, located, and given to an SDR by territory. Everything here is off until you switch it on. Leads that arrived before you switch qualification on are never touched."
    >
      <SettingRow label="Qualify new leads as they arrive" description={view.qualify_slot_ready ? "The marketing qualification agent (marketing.qualify) is on." : "Needs the marketing.qualify agent set up and switched on in Agents & Workflows first (sourcing.qualify is account research, a different agent)."}>
        <Switch label="Qualify new leads" checked={view.qualify_on} disabled={busy} onChange={(on) => void change({ qualify_on: on })} />
      </SettingRow>
      <SettingRow label="Find where a lead's person is when the form doesn't say" description={view.location_slot_ready ? "The location lookup (marketing.location) is on. MoltSets first, Exa as the fallback; never Apollo." : "Needs the marketing.location agent set up and switched on in Agents & Workflows first."}>
        <Switch label="Look up lead locations" checked={view.location_on} disabled={busy} onChange={(on) => void change({ location_on: on })} />
      </SettingRow>
      <SettingRow label="Accept qualified leads and give them an SDR" description="A Target lead is accepted and goes round the US or outside-US rotation in Lead routing. A Non-target one is set aside in the inbox (an approver can overturn that). A lead the agent marks Needs review waits for Annie.">
        <Switch label="Accept qualified leads" checked={view.auto_accept_on} disabled={busy} onChange={(on) => void change({ auto_accept_on: on })} />
      </SettingRow>
      <SettingRow label="Post new leads to the Marketing leads chat" description="Needs the Marketing leads space set up and enabled under Settings > Notifications. Tags the SDR the lead went to.">
        <Switch label="Post new leads to chat" checked={view.chat_post_on} disabled={busy} onChange={(on) => void change({ chat_post_on: on })} />
      </SettingRow>
      <SettingRow label="Start the marketing sequence for an assigned lead" description="The lead's person is added as a prospect and joins the Review and send sequence set for its type (demo request, event, ad or content). Every step lands in the SDR's Review; nothing sends by itself. Sequences per type are set by the Marketing agent in Settings > Sequences.">
        <Switch label="Start marketing sequences" checked={view.sequence_on} disabled={busy} onChange={(on) => void change({ sequence_on: on })} />
      </SettingRow>
      <SettingRow label="Tell approvers about marketing accounts with no SDR" description="One in-app notice a day to the approvers while any marketing account has no SDR.">
        <Switch label="Daily unassigned notice" checked={view.unassigned_notice_on} disabled={busy} onChange={(on) => void change({ unassigned_notice_on: on })} />
      </SettingRow>
      <SettingRow label="Route partnership leads to Partnerships" description="A lead the qualifier or a person puts on the Partnership side goes to the partner SDR set in Sourcing settings, with no rotation, and the Partner Leads chat post tags them. Sales leads keep the territory rotation. Off: partnership leads wait in the Partnerships inbox for a person.">
        <Switch label="Route partnership leads to Partnerships" checked={Boolean(view.partner_route_on)} disabled={busy} onChange={(on) => void change({ partner_route_on: on })} />
      </SettingRow>
      <SettingRow label="24-hour alert for partnership leads" description="Once, when no one has accepted, rejected or moved a partnership lead in 24 hours. Needs the Partnership leads space set up and enabled under Settings > Notifications; until then the lead only shows a Late tag in the inbox.">
        <Switch label="24-hour alert for partnership leads" checked={Boolean(view.partner_alert_on)} disabled={busy} onChange={(on) => void change({ partner_alert_on: on })} />
      </SettingRow>
      <SettingRow label="Take website form submissions" description="The website form webhook takes deliveries (it answers 404 while off). Also needs the signing secret and the form keys, under Settings > Integrations > Website forms.">
        <Switch label="Take website form submissions" checked={Boolean(view.website_webhook_on)} disabled={busy} onChange={(on) => void change({ website_webhook_on: on })} />
      </SettingRow>
      <SettingRow label="Post new website leads to chat" description="A chat post the moment a website lead arrives, before anyone is assigned: the Marketing leads space, or Partner Leads for a partnership form.">
        <Switch label="Post new website leads to chat" checked={Boolean(view.arrival_alert_on)} disabled={busy} onChange={(on) => void change({ arrival_alert_on: on })} />
      </SettingRow>
      <SettingRow label="Relay LinkedIn lead sheet rows into the inbox (old sheet path)" description="The old sheet path, not the LinkedIn API pull below. A row the LinkedIn lead sheet posts also becomes a lead here, with its campaign, so it is qualified and followed up like any other. One lead per sheet row. The sheet's own handling (the prospect and the email) is unchanged.">
        <Switch label="Relay LinkedIn lead form leads" checked={Boolean(view.linkedin_relay_on)} disabled={busy} onChange={(on) => void change({ linkedin_relay_on: on })} />
      </SettingRow>
      <SettingRow label="Pull LinkedIn lead form leads" description="The LinkedIn API path (the new one, separate from the sheet rows above). Lead form leads are read from LinkedIn every day at 06:00 IST once its connection is set up and on, and added to the inbox with their campaign and form name. Only responses submitted after the connection's start point are imported; nothing older. Nothing is sent.">
        <Switch label="Pull LinkedIn lead form leads" checked={Boolean(view.linkedin_pull_on)} disabled={busy} onChange={(on) => void change({ linkedin_pull_on: on })} />
      </SettingRow>
      <SettingRow label="Exa lookups a day" description={`${view.exa_today} used today. Past the cap, lookups use MoltSets only. You are told at the alert level.`}>
        <div className="flex items-center gap-2">
          <Input type="number" min={1} aria-label="Exa daily cap" defaultValue={view.exa_daily_cap} className="w-24" onBlur={(event) => Number(event.target.value) !== view.exa_daily_cap && void change({ exa_daily_cap: Number(event.target.value) })} />
          <Input type="number" min={1} aria-label="Exa alert level" defaultValue={view.exa_alert_at} className="w-24" onBlur={(event) => Number(event.target.value) !== view.exa_alert_at && void change({ exa_alert_at: Number(event.target.value) })} />
        </div>
      </SettingRow>
    </SettingsCard>
  );
}
