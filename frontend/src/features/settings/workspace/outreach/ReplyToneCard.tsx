import { useQueryClient } from "@tanstack/react-query";
import { MessageSquareText } from "lucide-react";
import { useState } from "react";

import type { ToneBackfillPreview } from "@/shared/api/generated/model";
import { getGetReplyToneReadQueryKey, previewReplyToneBackfill, runReplyToneBackfill, switchReplyToneRead, useGetReplyToneRead } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, ErrorState, Skeleton, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const csvCell = (value: string | null | undefined) => `"${(value ?? "").replace(/"/g, '""')}"`; // prettier-ignore
const sheetOf = (preview: ToneBackfillPreview) =>
  ["Campaign,Person,Replied on,Reply,Tone,Sure?,Why", ...preview.samples.map((row) => [row.campaign, row.person, row.replied_on, row.reply, row.tone, row.sure, row.why].map(csvCell).join(","))].join("\n");

function download(preview: ToneBackfillPreview) {
  const url = URL.createObjectURL(new Blob([sheetOf(preview)], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "reply-tone-first-reads.csv";
  link.click();
  URL.revokeObjectURL(url);
}

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "never");

/** Reads each new campaign reply once for how it sounds, for the campaign funnel: the switch, what it did lately, and the one-time read of the last 60 days. */
export function ReplyToneCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const query = useGetReplyToneRead();
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<ToneBackfillPreview | null>(null);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error || !query.data) return <ErrorState title="Reply tone read didn't load" />;
  const status = query.data;
  const editable = canEdit && status.can_edit;
  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const put = (next: typeof status) => queryClient.setQueryData(getGetReplyToneReadQueryKey(), next);
  return (
    <SettingsCard
      title="Reply tone read"
      icon={<MessageSquareText aria-hidden className="size-4 text-fg-muted" />}
      description={`Reads each new campaign reply once to tell positive from negative, for the campaign funnel. A rep's own tag always wins. Each read is a small model call, capped at ${status.cap_per_hour} an hour and ${status.per_pass} a minute.`}
    >
      <SettingRow label="Read new replies" description="Off until an admin turns it on. Turning it off stops new reads; what was read stays.">
        <Switch
          checked={status.on}
          disabled={!editable || busy}
          label={status.on ? "On" : "Off"}
          onChange={(on) => void act(async () => { put(await switchReplyToneRead({ on })); toast.success(on ? "Reply tone read is on" : "Reply tone read is off"); })} // prettier-ignore
        />
      </SettingRow>
      <SettingRow label="Status" description={status.note ?? undefined} stacked>
        <p className="text-sm text-fg" data-testid="tone-status">
          {status.reads_24h} read in the last 24 hours · {status.waiting} waiting to be read · last read {when(status.last_read_at)}
        </p>
      </SettingRow>
      <SettingRow label="Read replies from the last 60 days" description="One time. First see what it would do: how many replies, what it would cost, and a sample of real reads. Nothing is stored from the preview." stacked>
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" disabled={!editable || busy} onClick={() => void act(async () => setPreview(await previewReplyToneBackfill()))}>
              {busy && !preview ? "Reading a sample…" : "Preview"}
            </Button>
            {status.backfill_queued ? <span className="text-sm text-fg-muted">Queued: the last 60 days are being read{status.on ? "" : " once the switch is on"}.</span> : null}
          </div>
          {preview ? (
            <div className="flex flex-col gap-2 rounded-lg border border-line-subtle p-3" data-testid="tone-preview">
              <p className="text-sm text-fg">
                {preview.replies} replies from the last {preview.days} days are unread. At about ${preview.per_read_usd.toFixed(4)} a read that is about ${preview.estimated_cost_usd.toFixed(2)}.
                {preview.note ? ` ${preview.note}` : ""}
              </p>
              {preview.samples.length ? (
                <ul className="flex flex-col gap-1 text-sm text-fg-muted">
                  {preview.samples.slice(0, 5).map((row, index) => (
                    <li key={index}>
                      {row.person} ({row.campaign}): <span className="font-medium text-fg">{row.tone}</span>
                      {row.sure ? `, ${row.sure}` : ""}
                      {row.why ? `: ${row.why}` : ""}
                    </li>
                  ))}
                </ul>
              ) : null}
              <div className="flex flex-wrap gap-2">
                {preview.samples.length ? (
                  <Button variant="secondary" onClick={() => download(preview)}>
                    Download the {preview.samples.length} sample reads
                  </Button>
                ) : null}
                <Button disabled={busy || status.backfill_queued || preview.replies === 0} onClick={() => void act(async () => { put(await runReplyToneBackfill()); setPreview(null); toast.success("The last 60 days are queued"); })}> {/* prettier-ignore */}
                  Run it
                </Button>
              </div>
            </div>
          ) : null}
        </div>
      </SettingRow>
    </SettingsCard>
  );
}
