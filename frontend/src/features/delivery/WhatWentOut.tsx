import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { clockTime } from "@/features/outreach/goesOut";
import { LinkedInProgressLine } from "@/features/outreach/LinkedInProgressLine";
import { anyWaiting, POLL_WHILE_WAITING } from "@/features/outreach/linkedinProgress";
import { getGetDeliveriesQueryKey, getGetReviewPageQueryKey, useGetDeliveries } from "@/shared/api/generated/outreach/outreach";
import type { DeliveryItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { useNow } from "@/shared/lib/useNow";
import { Button, Segmented, Tag } from "@/shared/ui";
import { deliveryLine, STATE_COLORS, STATE_LABELS } from "./deliveryWords";
import { TheirTime } from "@/features/reach/TheirTime";
import { PauseCampaignButton } from "@/features/outreach/PauseCampaignButton";
import { NeedsYouActions } from "./NeedsYouActions";
import { useSendNow } from "./useSendNow";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
type TabName = "needs_you" | "queued" | "sent";
const SENT = new Set(["sent", "done_by_hand", "bounced"]);

function inTab(item: DeliveryItem, tab: TabName): boolean {
  if (tab === "needs_you") return item.state === "needs_you";
  if (tab === "sent") return SENT.has(item.state);
  return !SENT.has(item.state) && item.state !== "needs_you";
}

function Row({ item, now, onDone }: { item: DeliveryItem; now: Date; onDone: () => void }) {
  const sendNow = useSendNow(onDone);
  const waiting = item.kind === "step" && (item.state === "queued" || item.state === "retrying");
  return (
    // The "Sort it out" link on My day's Up next lands here (#delivery-<kind>-<id>) and the row lights up while it's the target.
    <li id={`delivery-${item.kind}-${item.id}`} className="flex flex-col gap-1.5 py-2.5 target:-mx-2 target:rounded-md target:bg-accent-soft target:px-2">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <Link to={`/prospects/${item.contact_id}`} className="min-w-0 truncate font-medium text-fg hover:underline">
          {item.name}
        </Link>
        {item.account ? <span className="min-w-0 truncate text-fg-muted">{item.account}</span> : null}
        <Tag color="gray">{item.channel_label}</Tag>
        {item.state === "needs_you" || item.state === "queued" ? null : <Tag color={STATE_COLORS[item.state] ?? "gray"}>{STATE_LABELS[item.state] ?? item.state}</Tag>}
      </div>
      <LinkedInProgressLine item={item} now={now} />
      <p className="text-sm break-words text-fg-muted">{deliveryLine(item, now)}</p>
      {item.state === "queued" || item.state === "retrying" ? <TheirTime timezone={item.timezone} prospectId={item.contact_id} goesAt={item.channel === "email" || item.channel === "reply_email" ? item.at : null} /> : null}
      {item.state === "needs_you" ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <NeedsYouActions step={item} onDone={onDone} />
          {item.reason_code === "not_a_fit" && item.enrollment_id ? (
            <>
              <PauseCampaignButton enrollmentId={item.enrollment_id} name={item.name} account={item.account_id ? { id: item.account_id, name: item.account ?? "the account" } : undefined} onChanged={onDone} />
              {item.account_id ? <PauseCampaignButton enrollmentId={item.enrollment_id} name={item.name} account={{ id: item.account_id, name: item.account ?? "the account" }} scope="account" onChanged={onDone} /> : null}
            </>
          ) : null}
        </div>
      ) : null}
      {waiting ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <Button size="xs" disabled={sendNow.busy} onClick={() => sendNow.send({ id: item.id, channel: item.channel, name: item.name, timezone: item.timezone, scheduled_for: item.at })}>
            Send now
          </Button>
          {sendNow.notice}
        </div>
      ) : null}
    </li>
  );
}

function Rows({ items, now, onDone }: { items: DeliveryItem[]; now: Date; onDone: () => void }) {
  return (
    <ul className="divide-y divide-line-subtle">
      {items.map((item) => (
        <Row key={`${item.kind}:${item.id}`} item={item} now={now} onDone={onDone} />
      ))}
    </ul>
  );
}

/** What went out today, what's waiting, and what needs you (spec 40.3). A failure keeps the card red until it's handled, and never drops off by itself. */
export function WhatWentOut() {
  const queryClient = useQueryClient();
  const now = useNow();
  // Every few seconds while a LinkedIn step waits for Watchtower to confirm it.
  const query = useGetDeliveries({ tz: TZ }, { query: { refetchInterval: (state) => (anyWaiting(state.state.data?.items) ? POLL_WHILE_WAITING : 60_000) } });
  const data = query.data;
  const [picked, setPicked] = useState<TabName | null>(null);
  const { hash } = useLocation();
  if (!data) return null;
  const { counts, items } = data;
  const tab: TabName = picked ?? (counts.needs_you ? "needs_you" : "queued");
  const shown = items.filter((item) => inTab(item, tab));
  const goLive = shown.filter((item) => item.from_go_live);
  const rest = shown.filter((item) => !item.from_go_live);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: getGetDeliveriesQueryKey({ tz: TZ }) });
    void queryClient.invalidateQueries({ queryKey: getGetReviewPageQueryKey({ tz: TZ }) });
  };
  // Arriving from Up next's "Sort it out": say how many more need them, as the one they came for is lit up.
  const landed = shown.some((item) => hash === `#delivery-${item.kind}-${item.id}` && item.state === "needs_you");
  const nothing = { needs_you: "Nothing needs you.", queued: "Nothing's waiting to go.", sent: "Nothing's gone yet today." }[tab];
  return (
    <section id="what-went-out" data-tour="what-went-out" aria-label="What went out today" className={cn("flex scroll-mt-14 flex-col gap-3 rounded-lg border bg-surface p-4", counts.needs_you ? "border-danger" : "border-line")}>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-fg">What went out today</h2>
          <p className="text-xs text-fg-muted">
            {counts.sent} sent · {counts.queued} queued · {counts.retrying} retrying · <span className={cn(counts.needs_you ? "font-medium text-danger" : undefined)}>{counts.needs_you} need you</span>
          </p>
        </div>
        <Segmented<TabName>
          label="What to show"
          value={tab}
          onChange={setPicked}
          options={[
            { value: "needs_you", label: `Needs you ${counts.needs_you}` },
            { value: "queued", label: `Queued ${counts.queued + counts.retrying}` },
            { value: "sent", label: `Sent ${counts.sent}` },
          ]}
        />
      </div>
      {landed && counts.needs_you > 1 ? <p className="text-xs font-medium text-danger">{counts.needs_you - 1} more need you below.</p> : null}
      {data.no_inbox ? (
        <p className="text-xs text-fg-muted">
          No outreach inbox can send today.{" "}
          <Link to="/settings/inboxes" className="text-accent hover:underline">
            Connect one in Settings
          </Link>
        </p>
      ) : (
        data.email_lines.map((line) => (
          <p key={line.email} className="text-xs text-fg-muted">
            Emails today: {line.sent} of {line.cap} from {line.email}
            {line.next_at ? ` · next at ${clockTime(line.next_at, now)}` : ""}
          </p>
        ))
      )}
      {shown.length ? (
        <div className="max-h-96 overflow-y-auto">
          {goLive.length ? (
            <>
              <h3 className="pt-1 text-xs font-medium tracking-wide text-fg-subtle uppercase">From go-live day</h3>
              <Rows items={goLive} now={now} onDone={refresh} />
              {rest.length ? <h3 className="pt-3 text-xs font-medium tracking-wide text-fg-subtle uppercase">Since then</h3> : null}
            </>
          ) : null}
          <Rows items={rest} now={now} onDone={refresh} />
        </div>
      ) : (
        <p className="text-sm text-fg-muted">{nothing}</p>
      )}
    </section>
  );
}
