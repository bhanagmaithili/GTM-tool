import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Inbox, Send } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import {
  disconnectReportSender,
  disconnectSharedInbox,
  reportSender,
  reportSenderConnectUrl,
  setReportSender,
  setSharedInbox,
  setSyncSchedule,
  sharedInbox,
  sharedInboxConnectUrl,
  syncSchedule,
  syncSharedInbox,
} from "@/shared/api/legacyIntegrations";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Input, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

async function attempt(work: () => Promise<unknown>, done: string, after?: () => Promise<unknown>) {
  try {
    await work();
    if (done) toast.success(done);
    await after?.();
  } catch (error) {
    toast.error(isApiError(error) ? error.message : "That didn't work");
  }
}

/** The mailbox reps CC to file email on a deal, and whether only those CCs are tracked. */
export function SharedInboxCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const inbox = useQuery({ queryKey: ["settings-shared-inbox"], queryFn: sharedInbox });
  const schedule = useQuery({ queryKey: ["settings-sync-schedule"], queryFn: syncSchedule });
  const { draft, setDraft, dirty, discard, commit } = useDraft<string>(inbox.data ? (inbox.data.inbox ?? "") : undefined);
  if (inbox.isLoading || draft === undefined) return <Skeleton className="h-56" />;
  const i = inbox.data;
  const address = draft.trim().toLowerCase();
  const base = i?.inbox || (address.includes("@") ? address : "");
  const [local, domain] = base.split("@");
  const minutes = Math.max(1, Math.round((i?.interval_seconds ?? 180) / 60));
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["settings-shared-inbox"] });
  const save = () =>
    attempt(
      () => setSharedInbox(address),
      "Shared mailbox saved",
      async () => commit(address),
    );
  const connect = () =>
    attempt(async () => {
      if (dirty) await setSharedInbox(address);
      window.location.href = (await sharedInboxConnectUrl()).url;
    }, "");
  const zippyOnly = schedule.data?.zippy_only_email_sync ?? false;
  const setZippyOnly = (on: boolean) => {
    const what = on
      ? "Track only email CC'd to a deal alias? Matching by contact and bulk inbox sync pause; email already logged stays."
      : "Track email by contact again, and resume bulk inbox sync?";
    if (!window.confirm(what)) return;
    void attempt(
      () => setSyncSchedule({ zippy_only_email_sync: on }),
      on ? "Only CC'd email is tracked now" : "Email is matched by contact again",
      () => queryClient.invalidateQueries({ queryKey: ["settings-sync-schedule"] }),
    );
  };

  return (
    <SettingsCard
      title="Shared inbox"
      icon={<Inbox aria-hidden className="size-4 text-fg-muted" />}
      status={
        i?.last_error ? (
          <Tag color="red">Needs attention</Tag>
        ) : i?.configured ? (
          <Tag color="green">Connected</Tag>
        ) : i?.inbox ? (
          <Tag color="amber">Not connected</Tag>
        ) : (
          <Tag>Not set up</Tag>
        )
      }
      description={
        base
          ? `Reps CC ${local}+deal-name@${domain} on an email and it's filed on that deal. The mailbox is checked every ${minutes} minutes.`
          : "One mailbox reps CC to file an email on a deal: each deal gets its own alias of it."
      }
      actions={
        canEdit ? (
          <>
            {i?.configured ? (
              <>
                <Button size="sm" variant="ghost" onClick={() => void attempt(syncSharedInbox, "Checking the mailbox now", refresh)}>
                  Sync now
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    window.confirm("Disconnect the shared inbox? CC'd email stops being filed until it's reconnected.") &&
                    void attempt(disconnectSharedInbox, "Shared inbox disconnected", refresh)
                  }
                >
                  Disconnect
                </Button>
              </>
            ) : null}
            <Button size="sm" variant={i?.configured ? "secondary" : "primary"} disabled={!address.includes("@")} onClick={() => void connect()}>
              {i?.configured ? "Reconnect" : "Connect Gmail"}
            </Button>
          </>
        ) : undefined
      }
      save={{ dirty, onSave: () => void save(), onDiscard: discard, disabled: !address.includes("@"), label: "Save address" }}
      readOnlyNote={canEdit ? undefined : "Only admins can change the shared inbox."}
    >
      <SettingRow label="Mailbox address" description="Connect Gmail as this mailbox after saving it.">
        <Input
          type="email"
          aria-label="Shared mailbox address"
          value={draft}
          disabled={!canEdit}
          placeholder="zippy@beacon.li"
          onChange={(event) => setDraft(event.target.value)}
          className="h-8 w-64"
        />
      </SettingRow>
      {i?.connected_email ? (
        <SettingRow label="Connected" description={i.connected_at ? `Since ${formatDateTime(i.connected_at)}` : undefined}>
          <span className="text-sm text-fg">{i.connected_email}</span>
        </SettingRow>
      ) : null}
      <SettingRow label="Last checked">
        <span className="text-sm text-fg">{i?.last_sync_epoch ? formatRelative(new Date(i.last_sync_epoch * 1000).toISOString()) : "Not yet"}</span>
      </SettingRow>
      <SettingRow label="Track only CC'd email" description="On: only email CC'd to a deal alias is logged. Matching by contact and every rep's bulk inbox sync pause.">
        <Switch checked={zippyOnly} disabled={!canEdit || schedule.isLoading} label="Track only CC'd email" onChange={setZippyOnly} />
      </SettingRow>
      {i?.last_error ? (
        <SettingRow label="Last problem">
          <span className="text-sm text-danger">{i.last_error}</span>
        </SettingRow>
      ) : null}
    </SettingsCard>
  );
}

/** The mailbox every automatic email is sent from. */
export function ReportSenderCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const sender = useQuery({ queryKey: ["settings-report-sender"], queryFn: reportSender });
  const { draft, setDraft, dirty, discard, commit } = useDraft<string>(sender.data ? (sender.data.sender_email ?? "") : undefined);
  if (sender.isLoading || draft === undefined) return <Skeleton className="h-56" />;
  const r = sender.data;
  const address = draft.trim().toLowerCase();
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["settings-report-sender"] });
  const connect = () =>
    attempt(async () => {
      if (dirty) await setReportSender(address);
      window.location.href = (await reportSenderConnectUrl()).url;
    }, "");

  return (
    <SettingsCard
      title="Report sender"
      icon={<Send aria-hidden className="size-4 text-fg-muted" />}
      status={
        r?.configured ? (
          <Tag color="green">Ready to send</Tag>
        ) : r?.connected_email ? (
          <Tag color="red">Needs reconnecting</Tag>
        ) : r?.sender_email ? (
          <Tag color="amber">Not connected</Tag>
        ) : (
          <Tag>Not set up</Tag>
        )
      }
      description="Every automatic email goes out from this mailbox: pod call reports, the weekly digest, the team activity report, pre-meeting briefs, stage-change alerts and account-assignment notices."
      actions={
        canEdit ? (
          <>
            {r?.connected_email ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  window.confirm("Disconnect the report sender? No automatic email goes out until it's reconnected.") &&
                  void attempt(disconnectReportSender, "Report sender disconnected", refresh)
                }
              >
                Disconnect
              </Button>
            ) : null}
            <Button size="sm" variant={r?.configured ? "secondary" : "primary"} disabled={!address.includes("@")} onClick={() => void connect()}>
              {r?.connected_email ? "Reconnect" : "Connect Gmail"}
            </Button>
          </>
        ) : undefined
      }
      save={{
        dirty,
        onSave: () =>
          void attempt(
            () => setReportSender(address),
            "Sender saved",
            async () => commit(address),
          ),
        onDiscard: discard,
        disabled: !address.includes("@"),
        label: "Save address",
      }}
      readOnlyNote={canEdit ? undefined : "Only admins can change the report sender."}
    >
      <SettingRow label="Send from" description="Connect Gmail signed in as this same mailbox, and allow sending.">
        <Input
          type="email"
          aria-label="Report sender address"
          value={draft}
          disabled={!canEdit}
          placeholder="reports@beacon.li"
          onChange={(event) => setDraft(event.target.value)}
          className="h-8 w-64"
        />
      </SettingRow>
      {r?.connected_email ? (
        <SettingRow label="Connected" description={r.connected_at ? `Since ${formatDateTime(r.connected_at)}` : undefined}>
          <span className="flex flex-wrap items-center gap-2 text-sm text-fg">
            {r.connected_email}
            <Tag color={r.has_send_scope ? "green" : "red"}>{r.has_send_scope ? "Can send" : "Can't send: reconnect"}</Tag>
          </span>
        </SettingRow>
      ) : null}
      {r?.last_error ? (
        <SettingRow label="Problem">
          <span className="text-sm text-danger">{r.last_error}</span>
        </SettingRow>
      ) : null}
    </SettingsCard>
  );
}
