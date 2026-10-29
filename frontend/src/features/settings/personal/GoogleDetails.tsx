import { Plus, RefreshCw } from "lucide-react";

import type { MyMailboxes } from "@/shared/api/generated/model";
import type { PersonalSync } from "@/shared/api/legacyIntegrations";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Tag } from "@/shared/ui";
import { mailboxState } from "../mailboxes/mailboxState";
import { connectGoogle } from "./useGmailSync";

interface Props {
  sync: PersonalSync | undefined;
  mailboxes: MyMailboxes | undefined;
  syncing: boolean;
  onSyncNow: () => void;
}

/** Each mailbox that feeds the CRM, when it last synced, and what went wrong if something did. */
export function GoogleDetails({ sync, mailboxes, syncing, onSyncNow }: Props) {
  const boxes = mailboxes?.mailboxes ?? [];
  return (
    <div className="flex flex-col gap-3">
      {boxes.length ? (
        <ul className="flex flex-col gap-2">
          {boxes.map((box) => {
            const state = mailboxState(box.state);
            return (
              <li key={box.id} className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate text-sm text-fg">{box.primary ? `${box.address} · sends your CRM email` : box.address}</p>
                  <p className="text-xs text-fg-muted">
                    {box.last_error && box.state !== "connected" ? box.last_error : state.hint}
                    {box.last_synced_at ? ` Last synced ${formatRelative(box.last_synced_at)}.` : ""}
                  </p>
                </div>
                <Tag color={state.tone}>{state.label}</Tag>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">Connect the Google account you email prospects from. The first connection brings in the last 90 days.</p>
      )}
      {sync?.connected ? (
        <p className="text-xs text-fg-muted">
          {sync.last_sync_epoch ? `Checked ${formatDateTime(new Date(sync.last_sync_epoch * 1000))}; it checks again every 10 minutes.` : "The first scan is running."}
          {sync.backfill_completed ? " The last 90 days are all in." : " The last 90 days are still coming in."}
        </p>
      ) : null}
      {sync?.last_error ? <p className="text-xs text-danger">{`Last problem: ${sync.last_error}`}</p> : null}
      {sync?.connected ? (
        <>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="ghost" onClick={onSyncNow} disabled={syncing}>
              <RefreshCw className={syncing ? "animate-spin" : undefined} /> {syncing ? "Syncing…" : "Sync now"}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => void connectGoogle()}>
              <Plus /> Connect another mailbox
            </Button>
          </div>
          <p className="text-xs text-fg-subtle">Send from a second address (beaconli.com, say)? Connect that mailbox too, or its email won't reach the CRM.</p>
        </>
      ) : (
        <p className="text-xs text-fg-subtle">One Google sign-in connects Gmail, your calendar and sending. Google asks once; tick every box it shows.</p>
      )}
    </div>
  );
}
