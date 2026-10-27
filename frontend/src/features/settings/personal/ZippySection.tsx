import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { Link } from "react-router-dom";

import { isApiError } from "@/shared/api/http";
import { disconnectPersonal, personalConnectUrl, personalSync, syncPersonalNow } from "@/shared/api/legacyIntegrations";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { KnowledgeFolder } from "./KnowledgeFolder";

function Permission({ granted, what }: { granted?: boolean; what: string }) {
  return <Tag color={granted ? "green" : "amber"}>{granted ? `${what}: allowed` : `${what}: missing`}</Tag>;
}

/** What Zippy may do with your Google account, and the Drive folders it reads. */
export function ZippySection({ me }: SectionProps) {
  const queryClient = useQueryClient();
  const isAdmin = me.is_admin && !me.impersonated_by;
  const status = useQuery({ queryKey: ["settings-personal-sync"], queryFn: personalSync });
  const sync = status.data;
  const ready = Boolean(sync?.connected && sync.has_drive_scope);

  const act = async (work: () => Promise<unknown>, done: string) => {
    try {
      await work();
      toast.success(done);
      await queryClient.invalidateQueries({ queryKey: ["settings-personal-sync"] });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    }
  };
  const connect = async () => {
    try {
      window.location.href = (await personalConnectUrl()).url;
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the Google connection");
    }
  };

  if (status.isLoading) return <Skeleton className="h-64" />;
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Zippy's access"
        icon={<Bot aria-hidden className="size-4 text-fg-muted" />}
        status={ready ? <Tag color="green">Connected</Tag> : <Tag color="amber">Setup needed</Tag>}
        description="Zippy searches your Drive, drafts documents into it, and replies from the CRM, all through your Google connection."
        actions={
          sync?.connected ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => void act(syncPersonalNow, "Sync started")}>
                Sync now
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  if (window.confirm("Disconnect your Gmail? Activity already synced stays in the CRM.")) void act(disconnectPersonal, "Gmail disconnected");
                }}
              >
                Disconnect
              </Button>
              <Button size="sm" variant="secondary" onClick={() => void connect()}>
                Reconnect
              </Button>
            </>
          ) : (
            <Button size="sm" variant="primary" onClick={() => void connect()}>
              Connect my Gmail
            </Button>
          )
        }
      >
        {sync?.connected ? (
          <>
            <SettingRow label="Google account">
              <span className="text-sm text-fg">{sync.email_address}</span>
            </SettingRow>
            <SettingRow label="Last synced">
              <span className="text-sm text-fg">{sync.last_sync_epoch ? formatDateTime(new Date(sync.last_sync_epoch * 1000)) : "Not yet"}</span>
            </SettingRow>
            <SettingRow label="Permissions" description="Reconnect and allow anything missing.">
              <span className="flex flex-wrap gap-1.5">
                <Permission granted={sync.has_calendar_scope} what="Calendar" />
                <Permission granted={sync.has_drive_scope} what="Drive" />
                <Permission granted={sync.has_send_scope} what="Send email" />
              </span>
            </SettingRow>
            {!sync.has_send_scope ? <p className="px-4 py-2.5 text-sm text-warning">Replying from the CRM is off until you reconnect and allow sending email.</p> : null}
          </>
        ) : (
          <p className="px-4 py-3 text-sm text-fg-muted">
            Connect your Gmail here or under{" "}
            <Link to="/settings/email" className="text-fg underline-offset-2 hover:underline">
              Email & calendar
            </Link>
            ; Drive access comes with it.
          </p>
        )}
      </SettingsCard>
      {isAdmin ? <KnowledgeFolder scope="admin" connected={ready} canChange={isAdmin} /> : null}
      <KnowledgeFolder scope="user" connected={ready} canChange />
      <p className="text-xs text-fg-muted">
        Zippy reads Google Docs, Sheets and Slides, PDFs and Office files, and transcribes audio and video up to 200 MB or 90 minutes. Anything else is skipped, not failed. Folders
        don&apos;t re-sync on a schedule: press Sync changes after adding files.
      </p>
    </div>
  );
}
