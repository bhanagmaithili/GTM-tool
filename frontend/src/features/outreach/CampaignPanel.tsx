import { ExternalLink, Pause, Play, RefreshCw, Rocket } from "lucide-react";
import { useState } from "react";

import type { AiSequence } from "@/shared/api/generated/model";
import {
  aiSequenceReplies,
  launchAiSequence,
  pauseAiSequence,
  resumeAiSequence,
  syncAiSequence,
  type CampaignReply,
  type CampaignSync,
} from "@/shared/api/legacyOutreach";
import { formatDateTime, humanize } from "@/shared/lib/format";
import { usePreference } from "@/shared/session/preferences";
import { Button, Field, Input, Tag, toast } from "@/shared/ui";

const INSTANTLY_CAMPAIGNS = "https://app.instantly.ai/app/campaigns";
const STAT_KEYS = ["emails_sent_count", "open_count", "reply_count", "bounced_count"] as const;
const STAT_LABELS: Record<(typeof STAT_KEYS)[number], string> = { emails_sent_count: "Sent", open_count: "Opens", reply_count: "Replies", bounced_count: "Bounced" };

function text(value: unknown): string {
  return typeof value === "string" ? value.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim() : "";
}

interface Props {
  sequence: AiSequence;
  prospectEmail: string | null;
  canEdit: boolean;
  stopReason: string | null;
  approved: boolean;
  onApprove: (approved: boolean) => void;
  onChanged: () => void;
}

/** Launch the AI sequence as its own Instantly campaign, then watch and steer it. */
export function CampaignPanel({ sequence: seq, prospectEmail, canEdit, stopReason, approved, onApprove, onChanged }: Props) {
  const [account, setAccount] = usePreference("outreach.sending_account", "");
  const [busy, setBusy] = useState(false);
  const [sync, setSync] = useState<CampaignSync | null>(null);
  const [replies, setReplies] = useState<CampaignReply[] | null>(null);

  const run = async <T,>(action: () => Promise<T>, done?: string): Promise<T | undefined> => {
    setBusy(true);
    try {
      const result = await action();
      if (done) toast.success(done);
      onChanged();
      return result;
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
      return undefined;
    } finally {
      setBusy(false);
    }
  };

  if (!seq.instantly_campaign_id) {
    if (!canEdit) return null;
    const blocked = stopReason ?? (!prospectEmail ? "they have no email address" : null);
    return (
      <section aria-label="Launch" className="flex flex-col gap-3 rounded-lg border border-line bg-surface-raised p-3 text-sm">
        <Field label="Send from (your Instantly sending account)">
          <Input value={account} onChange={(event) => setAccount(event.target.value.trim())} placeholder="you@beacon.li" />
        </Field>
        <label className="flex items-start gap-2 text-fg">
          <input type="checkbox" className="mt-0.5 accent-accent" checked={approved} onChange={(event) => onApprove(event.target.checked)} />
          I read every step and the timing. Instantly stops the sequence when they reply; opens and clicks are tracked.
        </label>
        {blocked ? <p className="text-warning">Can&apos;t launch: {blocked}.</p> : null}
        <Button
          variant="primary"
          className="self-start"
          disabled={!approved || !account || Boolean(blocked)}
          loading={busy}
          onClick={() => void run(() => launchAiSequence(seq.id, account), "Launched in Instantly")}
        >
          <Rocket /> Launch in Instantly
        </Button>
      </section>
    );
  }

  const paused = (seq.instantly_campaign_status ?? "").toLowerCase() === "paused" || seq.status === "paused";
  return (
    <section aria-label="Instantly campaign" className="flex flex-col gap-3 rounded-lg border border-line bg-surface-raised p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Tag color="green">Live in Instantly</Tag>
        {seq.instantly_campaign_status ? <Tag color={paused ? "amber" : "blue"}>{humanize(seq.instantly_campaign_status)}</Tag> : null}
        <span className="truncate text-xs text-fg-subtle">Campaign {seq.instantly_campaign_id}</span>
        <span className="flex-1" />
        {canEdit ? (
          <>
            <Button size="sm" variant="ghost" loading={busy} onClick={() => void run(() => syncAiSequence(seq.id)).then((result) => result && setSync(result))}>
              <RefreshCw /> Sync
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => (paused ? resumeAiSequence(seq.id) : pauseAiSequence(seq.id)), paused ? "Campaign resumed" : "Campaign paused")}>
              {paused ? <Play /> : <Pause />} {paused ? "Resume" : "Pause"}
            </Button>
          </>
        ) : null}
        <Button asChild size="sm" variant="ghost">
          <a href={INSTANTLY_CAMPAIGNS} target="_blank" rel="noreferrer">
            Instantly <ExternalLink />
          </a>
        </Button>
      </div>
      {sync?.analytics ? (
        <dl className="grid grid-cols-4 gap-2">
          {STAT_KEYS.map((key) => (
            <div key={key} className="rounded-md bg-surface p-2">
              <dt className="text-xs text-fg-muted">{STAT_LABELS[key]}</dt>
              <dd className="text-base font-semibold text-fg tabular-nums">{String(sync.analytics?.[key] ?? 0)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {replies === null ? (
        <Button size="sm" variant="ghost" className="self-start" onClick={() => void aiSequenceReplies(seq.id).then((result) => setReplies(result.replies)).catch(() => toast.error("Replies didn't load"))}>
          Show replies
        </Button>
      ) : replies.length ? (
        <ul className="flex flex-col gap-2">
          {replies.map((reply, index) => (
            <li key={reply.id ?? index} className="rounded-md bg-surface p-2">
              <div className="text-xs text-fg-muted">
                {reply.from_email ?? "Reply"} · {reply.created_at || reply.timestamp ? formatDateTime(reply.created_at ?? reply.timestamp ?? "") : ""}
              </div>
              {text(reply.subject) ? <div className="font-medium text-fg">{text(reply.subject)}</div> : null}
              <p className="text-fg-muted">{text(reply.body).slice(0, 500)}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-fg-muted">No replies yet.</p>
      )}
    </section>
  );
}
