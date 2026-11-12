import { useQueryClient } from "@tanstack/react-query";
import { Inbox, Plus, RefreshCw, Unplug } from "lucide-react";
import { useState } from "react";

import type { InboxesOverview, InboxView } from "@/shared/api/generated/model";
import {
  changeOutreachInbox, changeOutreachInboxSignature, connectOutreachInbox, disconnectOutreachInbox, getGetOutreachInboxesQueryKey, refreshOutreachInboxSignature, resumeOutreachInbox, sendOutreachInboxTestMail, useGetOutreachInboxes, waiveOutreachInboxWarmup,
} from "@/shared/api/generated/outreach/outreach"; // prettier-ignore
import { isApiError } from "@/shared/api/http";
import { formatDate, formatDay, formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Badge, Button, Dialog, ErrorState, Input, Skeleton, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { AliasPicker } from "./AliasPicker";
import { FoundAliasCard } from "./FoundAliasCard";
import { MainMailboxCard } from "./MainMailboxCard";
import { SignatureEditor } from "./SignatureEditor";
import { RepLearningCard } from "./RepLearningCard";

const STATUS: Record<string, { label: string; tone: "success" | "info" | "warning" | "neutral" }> = {
  active: { label: "Sending", tone: "success" },
  warming: { label: "Warming up", tone: "info" },
  paused: { label: "Paused", tone: "warning" },
  disconnected: { label: "Disconnected", tone: "neutral" },
};

const WARMUP_MS = 21 * 24 * 60 * 60 * 1000;

/** The viewer's own calendar day, as a date field takes it. */
function localDay(now: Date): string {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

/** A warm-up date an admin picked is a calendar day kept at midnight UTC: shown as that day wherever the reader is. One stamped at connect is a real time, shown in the reader's zone. */
function warmupDay(stored: string): string {
  return /T00:00:00(\.0+)?(Z|\+00:?00)?$/.test(stored) ? formatDay(stored.slice(0, 10)) : formatDate(stored);
}

/** An inbox whose warm-up was skipped sends from the skip, or from 21 days after its warm-up date when that came first. The ramp counts from whichever it was. */
function skippedLine(inbox: InboxView, isAdmin: boolean): string {
  const byDate = new Date(inbox.can_send_from).getTime() === new Date(inbox.warmup_started_at).getTime() + WARMUP_MS;
  // The warm-up date is a calendar day kept at midnight UTC, so it's shown as that day wherever the reader is.
  if (byDate) return `Warm-up skipped. Sending since ${formatDay(inbox.can_send_from.slice(0, 10))}, 21 days after its warm-up date; the ramp counts from that day.`;
  return `Warm-up skipped. Sending since ${formatDate(inbox.can_send_from)}; the ramp counts from that day.${isAdmin ? " A warm-up date only changes this if its 21 days end before then." : ""}`;
}

function InboxCard({ inbox, isAdmin, showOwner, defaultCap, onChange }: { inbox: InboxView; isAdmin: boolean; showOwner: boolean; defaultCap: number; onChange: (next: InboxesOverview) => void }) {
  const now = useNow();
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const act = async (work: () => Promise<InboxesOverview>, done: string) => {
    setBusy(true);
    try {
      onChange(await work());
      toast.success(done);
      setLeaving(false);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const status = STATUS[inbox.status] ?? STATUS.disconnected;
  const connected = inbox.status !== "disconnected";
  const warming = inbox.status === "warming";
  return (
    <SettingsCard
      tour="inbox-card"
      title={inbox.email}
      icon={<Inbox aria-hidden className="size-4 text-fg-muted" />}
      status={<Badge tone={status.tone}>{status.label}</Badge>}
      description={[showOwner ? inbox.owner.name : null, inbox.kind === "alias" ? `Alias, sent through ${inbox.sends_through ?? "your mailbox"}` : null].filter(Boolean).join(" · ") || undefined}
      actions={
        <>
          {isAdmin && inbox.status === "paused" ? (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => resumeOutreachInbox(inbox.id), "Inbox resumed")}>
              Resume
            </Button>
          ) : null}
          {isAdmin && warming ? (
            <Button size="sm" disabled={busy} onClick={() => void act(() => waiveOutreachInboxWarmup(inbox.id), "It can send now")}>
              Skip warm-up
            </Button>
          ) : null}
          {inbox.can_change && connected ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setLeaving(true)}>
              <Unplug aria-hidden className="size-3.5" /> Disconnect
            </Button>
          ) : null}
        </>
      }
    >
      {inbox.paused_reason ? <SettingRow label="Why it's paused" description={`${inbox.paused_reason} Only an admin can resume it.`} /> : null}
      {inbox.last_error && inbox.last_error !== inbox.paused_reason ? <SettingRow label="Last problem" description={inbox.last_error} /> : null}
      <SettingRow label="Warm-up" description={warming ? `Can send campaign email from ${formatDate(inbox.can_send_from)}.` : inbox.warmup_waived ? skippedLine(inbox, isAdmin) : `Warm-up started ${warmupDay(inbox.warmup_started_at)}.`}>
        {isAdmin ? (
          <Input type="date" aria-label={`Warm-up start for ${inbox.email}`} className="w-40" disabled={busy} max={localDay(now)} value={inbox.warmup_started_at.slice(0, 10)} onChange={(event) => event.target.value && void act(() => changeOutreachInbox(inbox.id, { warmup_started_on: event.target.value }), "Warm-up date changed")} />
        ) : null}
      </SettingRow>
      <SettingRow label="Today" description={inbox.sent_today_manual ? `${inbox.sent_today_manual} of those by hand.` : "Sends by hand count too."}>
        <span className="text-sm whitespace-nowrap text-fg tabular-nums">
          {inbox.sent_today + inbox.sent_today_manual} of {inbox.cap_today}
        </span>
      </SettingRow>
      {isAdmin ? (
        <SettingRow label="Cap for this inbox" description={inbox.daily_cap ? "Its own. The ramp counts from the warm-up date above, and an old date means the full cap." : "From Settings → Outreach, until it's changed here. The ramp counts from the warm-up date above, and an old date means the full cap."}>
          <NumberField label={`Cap for ${inbox.email}`} value={inbox.daily_cap ?? defaultCap} min={1} max={200} disabled={busy} onChange={(daily_cap) => void act(() => changeOutreachInbox(inbox.id, { daily_cap }), "Cap changed")} />
        </SettingRow>
      ) : null}
      <SettingRow label="This week" description="An inbox pauses itself over the bounce line in Settings → Outreach.">
        <span className="text-sm whitespace-nowrap text-fg tabular-nums">
          {inbox.sent_7d} sent, {inbox.bounces_7d} bounced
        </span>
      </SettingRow>
      {connected ? (
        <SettingRow label="Signature" description={`Goes under everything from this inbox.${inbox.last_synced_at ? ` Mail last read ${formatRelative(inbox.last_synced_at, now)}.` : ""}`} stacked>
          <SignatureEditor
            label={`Signature for ${inbox.email}`}
            value={inbox.signature}
            canEdit={inbox.can_change}
            onSave={async (signature) => onChange(await changeOutreachInboxSignature(inbox.id, { signature }))}
            onTest={showOwner ? undefined : () => sendOutreachInboxTestMail(inbox.id)}
            testBlocked={warming ? `It's warming up, so nothing goes from it through the CRM until ${formatDate(inbox.can_send_from)}.` : inbox.status === "paused" ? "It's paused, so nothing goes from it." : null}
          >
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => refreshOutreachInboxSignature(inbox.id), "Signature taken from Gmail")}>
              <RefreshCw aria-hidden className="size-3.5" /> Use Gmail's
            </Button>
          </SignatureEditor>
        </SettingRow>
      ) : null}
      <Dialog
        open={leaving}
        onOpenChange={(open) => !open && setLeaving(false)}
        title={`Disconnect ${inbox.email}?`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setLeaving(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void act(() => disconnectOutreachInbox(inbox.id), "Inbox disconnected")}>
              Disconnect
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">It stops sending and being read. People already emailed from it wait until it's connected again, because their follow-ups stay on one inbox.</p>
      </Dialog>
    </SettingsCard>
  );
}

/** A rep's outreach inboxes, or everyone's for an admin: what each can send today, and why it can't. */
/** Rakesh, 3 Nov 2026: warmed domains send from day one; say which, from the setting. */
function warmUpLine(warmed: string[]): string {
  if (!warmed.length) return "A new inbox warms up for 21 days outside the CRM before it can send.";
  return `A new inbox on ${warmed.join(" or ")} sends from day one, ramping up to its cap; on any other domain it warms up for 21 days first.`;
}

export function InboxesSection({ me }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetOutreachInboxes();
  const [connecting, setConnecting] = useState(false);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data) return <ErrorState title="Outreach inboxes didn't load" />;
  const { inboxes, connect_blocked: blocked, default_cap: defaultCap, domains, is_admin: isAdmin, warmed_domains: warmed = [] } = query.data;
  const connect = async () => {
    setConnecting(true);
    try {
      window.location.assign((await connectOutreachInbox()).url);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start connecting");
      setConnecting(false);
    }
  };
  const mine = inboxes.filter((inbox) => inbox.owner.id === me.id);
  const others = inboxes.filter((inbox) => inbox.owner.id !== me.id);
  const changed = (next: InboxesOverview) => queryClient.setQueryData(getGetOutreachInboxesQueryKey(), next);
  const card = (inbox: InboxView, showOwner: boolean) =>
    inbox.status === "found" ? (
      <FoundAliasCard key={inbox.id} inbox={inbox} showOwner={showOwner} onChange={changed} />
    ) : (
      <InboxCard key={inbox.id} inbox={inbox} isAdmin={isAdmin} showOwner={showOwner} defaultCap={defaultCap} onChange={changed} />
    );
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="min-w-0 flex-1 basis-72 text-sm text-fg-muted">
          Campaign email goes from inboxes of your own{domains.length ? `, on ${domains.join(" or ")}` : ""}: a separate Google login, or an alias of a mailbox you've connected (your beacon.li one, a second one in Connections, or an outreach inbox with its own login). {warmUpLine(warmed)} Your main mailbox stays connected as it is.
        </p>
        <div className="flex flex-wrap gap-2">
          <AliasPicker blocked={blocked} hasInbox={mine.some((inbox) => inbox.kind !== "alias" && inbox.status !== "disconnected")} onAdded={(next) => queryClient.setQueryData(getGetOutreachInboxesQueryKey(), next)} />
          <Button variant="primary" data-tour="inbox-connect" disabled={Boolean(blocked) || connecting} title={blocked ?? undefined} onClick={() => void connect()}>
            <Plus aria-hidden className="size-4" /> {connecting ? "Opening Google…" : "Connect an inbox"}
          </Button>
        </div>
      </div>
      {blocked ? <p className="text-sm text-fg-muted">{blocked}</p> : null}
      <MainMailboxCard />
      {mine.map((inbox) => card(inbox, false))}
      {!mine.length && !others.length ? <p className="text-sm text-fg-muted">No inboxes connected yet.</p> : null}
      {others.length ? <h2 className="pt-2 text-sm font-medium text-fg">Everyone else's</h2> : null}
      {others.map((inbox) => card(inbox, true))}
      <RepLearningCard />
    </div>
  );
}
