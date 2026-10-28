import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Send } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import { disconnectReportSender, reportSender, reportSenderConnectUrl, setReportSender } from "@/shared/api/legacyIntegrations";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Input, Skeleton, Tag, toast } from "@/shared/ui";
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
