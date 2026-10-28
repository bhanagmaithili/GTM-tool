import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Mail, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";

import { isApiError } from "@/shared/api/http";
import { personalConnectUrl, personalSync, syncPersonalNow } from "@/shared/api/legacyIntegrations";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { MyMailboxesCard } from "@/features/settings/mailboxes/MyMailboxesCard";
import { NeverLogCard } from "@/features/settings/mailboxes/NeverLogCard";
import type { SectionProps } from "../sectionProps";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { guidance } from "./guidance";

const TEN_SECONDS = 10_000;
const TEN_MINUTES = 10 * 60_000;
const WATCH_FOR = 5 * 60_000;

const DOES = [
  { title: "Emails land on the right deal", text: "Mail with a prospect is filed on their deal and account timeline." },
  { title: "Prospects are matched", text: "Replies and new threads are matched to prospects by address." },
  { title: "Replies end sequences", text: "When a prospect answers your email, their sequence stops and the reply counts." },
  { title: "90 days of history", text: "The first connection brings in the last 90 days." },
];

/** Your Gmail and Google Calendar: connect once, and the CRM keeps itself up to date. */
export function EmailSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  // The sync asked for, and the problem an earlier run left behind (which says nothing about this one).
  const [requested, setRequested] = useState<{ at: number; earlier: string | null } | null>(null);
  const syncingSince = requested?.at ?? null;
  const status = useQuery({
    queryKey: ["settings-personal-sync"],
    queryFn: personalSync,
    // Watch a requested sync until it reports back.
    refetchInterval: syncingSince ? TEN_SECONDS : TEN_MINUTES,
  });
  const sync = status.data;
  useEffect(() => {
    if (!requested || !sync) return;
    const ran = (sync.last_sync_epoch ?? 0) * 1000 > requested.at;
    const failed = Boolean(sync.last_error) && sync.last_error !== requested.earlier;
    if (!ran && !failed) {
      // Nothing reported back for minutes: stop watching; the next scheduled sync picks it up.
      if (Date.now() - requested.at > WATCH_FOR) setRequested(null);
      return;
    }
    setRequested(null);
    if (sync.last_error) toast.error("The sync stopped", { description: sync.last_error });
    else toast.success("Sync finished", { description: "Your latest email and meetings are in." });
  }, [sync, requested, status.dataUpdatedAt]);
  const state = guidance(sync, Boolean(syncingSince));

  const connect = async () => {
    try {
      window.location.href = (await personalConnectUrl()).url;
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the Google connection");
    }
  };
  const syncNow = async () => {
    try {
      await syncPersonalNow();
      setRequested({ at: Date.now(), earlier: sync?.last_error ?? null });
      toast.success("Sync started", { description: "This page shows when it's done." });
      void queryClient.invalidateQueries({ queryKey: ["settings-personal-sync"] });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start a sync");
    }
  };

  if (status.isLoading) return <Skeleton className="h-64" />;
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Your Gmail and calendar"
        icon={<Mail aria-hidden className="size-4 text-fg-muted" />}
        status={<Tag color={state.tone}>{state.label}</Tag>}
        description={state.next}
        actions={
          <>
            {sync?.connected ? (
              <Button size="sm" variant="ghost" onClick={() => void syncNow()} disabled={Boolean(syncingSince)}>
                <RefreshCw className={syncingSince ? "animate-spin" : undefined} /> {syncingSince ? "Syncing…" : "Sync now"}
              </Button>
            ) : null}
            <Button size="sm" variant={sync?.connected ? "secondary" : "primary"} onClick={() => void connect()}>
              {sync?.connected ? "Reconnect" : "Connect my Gmail"}
            </Button>
          </>
        }
      >
        <SettingRow label="Connected account" description="The Gmail and calendar the CRM reads for you.">
          <span className="text-sm text-fg">{sync?.email_address ?? "None yet"}</span>
        </SettingRow>
        <SettingRow label="Last synced" description="New mail and meetings are checked every few minutes.">
          <span className="text-sm text-fg">{sync?.last_sync_epoch ? formatDateTime(new Date(sync.last_sync_epoch * 1000)) : "Not yet"}</span>
        </SettingRow>
        <SettingRow label="Calendar" description="Meetings on your calendar with prospects show up in Meetings and My day.">
          {sync?.connected ? <Tag color={sync.has_calendar_scope ? "green" : "amber"}>{sync.has_calendar_scope ? "Allowed" : "Missing: reconnect"}</Tag> : <Tag>Not connected</Tag>}
        </SettingRow>
        <SettingRow label="History" description="The first connection brings in the last 90 days.">
          {sync?.connected ? <Tag color={sync.backfill_completed ? "green" : "blue"}>{sync.backfill_completed ? "All in" : "Still coming in"}</Tag> : <Tag>Not started</Tag>}
        </SettingRow>
        {sync?.last_error ? (
          <SettingRow label="Last problem" description="What Google said the last time a sync failed.">
            <span className="text-sm text-danger">{sync.last_error}</span>
          </SettingRow>
        ) : null}
      </SettingsCard>
      <MyMailboxesCard />
      <NeverLogCard everyone={false} canEdit />
      <SettingsCard title="What syncing does for you" icon={<CalendarDays aria-hidden className="size-4 text-fg-muted" />}>
        <div className="grid gap-3 px-4 py-3 sm:grid-cols-2">
          {DOES.map((item) => (
            <div key={item.title}>
              <p className="text-sm font-medium text-fg">{item.title}</p>
              <p className="text-xs text-fg-muted">{item.text}</p>
            </div>
          ))}
        </div>
      </SettingsCard>
    </div>
  );
}
