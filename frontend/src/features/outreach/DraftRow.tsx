import { ChevronDown, Linkedin, Mail, MessageCircle, MessageSquare, Phone, Video } from "lucide-react";
import { useEffect, useRef } from "react";

import type { DraftCard } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { PersonLink } from "./PersonLink";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { theirClock } from "@/shared/lib/zones";
import { Badge, Tag, Tooltip } from "@/shared/ui";
import { AddressNeeded } from "./AddressNeeded";
import { DraftPanel } from "./DraftPanel";
import { HandTouchPanel } from "./HandTouchPanel";
import { isHandTouch } from "./handTouch";
import { lacksAddress } from "./cardFacts";
import { WatchtowerTagBadge } from "./WatchtowerTagBadge";
import { isHeld } from "./held";
import { useExpectClosed } from "./loop/useExpectClosed";
import { clockTime, goesOut, plannedWhen } from "./goesOut";

const ICON: Record<string, typeof Mail> = { email: Mail, reply_email: Mail, linkedin_connect: Linkedin, linkedin_message: Linkedin, reply_linkedin: Linkedin, call_task: Phone, whatsapp: MessageCircle, imessage: MessageSquare, video_pitch: Video };
const WATCHTOWER_TONE: Record<string, "neutral" | "info" | "success" | "danger"> = { Waiting: "neutral", Sent: "info", Accepted: "success", Failed: "danger" };

function whenText(card: DraftCard, now: Date): string | null {
  if (card.sent_at) return `Sent ${formatRelative(card.sent_at, now)}`;
  if (card.delivery_state === "needs_you") return "Needs you";
  if (card.delivery_state === "retrying" && card.next_attempt_at) return `Retrying at ${clockTime(card.next_attempt_at, now)}`;
  if (card.capacity_wait && !card.scheduled_for) return "Waiting for its inbox";
  if (card.watchtower === "Waiting") return card.watchtower_planned_at ? plannedWhen(card.watchtower_planned_at, now) : null;
  if ((card.status === "approved" || card.status === "scheduled") && card.send_after) return `Scheduled: ${goesOut(card.scheduled_for ?? card.send_after, now).replace("Goes out", "goes out")}`;
  if (card.status === "approved" || card.status === "scheduled") return card.scheduled_for && (card.status === "scheduled" || card.capacity_wait) ? goesOut(card.scheduled_for, now) : "Approved";
  return card.due_at ? `Due ${formatDateTime(card.due_at)}` : null;
}

interface Props {
  card: DraftCard;
  open: boolean;
  /** A link was sent to this one, so it's brought into view. */
  focused?: boolean;
  selected: boolean;
  readOnly: boolean;
  onToggle: () => void;
  onTick: (on: boolean) => void;
  onDone: () => void;
  onChanged: () => void;
  onCall: () => void;
  tour?: string;
  watchtowerOn?: boolean;
  watchtowerSends?: boolean;
  verifyMarkSent?: boolean;
}

/** One step for one person, in a line, opening to everything you need to approve it. */
export function DraftRow({ card, open, focused = false, selected, readOnly, onToggle, onTick, onDone, onChanged, onCall, tour, watchtowerOn, watchtowerSends, verifyMarkSent }: Props) {
  const now = useNow();
  useExpectClosed(card.id, onChanged); // Watchtower dropped an expectation because the CRM confirmed it: read the card again
  const Icon = ICON[card.channel] ?? Mail;
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (focused) row.current?.scrollIntoView?.({ block: "start" });
  }, [focused]);
  // A step held for Not a fit or a rejected person can't be approved, alone or together (4 Nov 2026).
  const fitHeld = isHeld(card);
  // A LinkedIn step for someone with no profile address can't be opened or matched: say so on the row, where the name link goes to their page to add it.
  const noAddress = lacksAddress(card) && card.status !== "sent" && !card.address_hint?.known_url;
  // A Sales Navigator address can't be matched to a public profile; Watchtower links it when the rep opens the profile once.
  const salesNav = (card.channel === "linkedin_connect" || card.channel === "linkedin_message") && card.status !== "sent" && /\/sales\//.test(card.contact.linkedin_url ?? "") && !/\/in\//.test(card.contact.linkedin_url ?? "");
  const byHand = isHandTouch(card.channel); // sent by the rep themselves: never approved, so never ticked
  const canTick = !readOnly && card.status === "draft" && !fitHeld && card.channel !== "call_task" && !byHand && card.opened && !card.drafting && card.body !== null;
  return (
    <li ref={row}>
      <div className={cn("flex items-center gap-2 px-3 py-2.5", open && "bg-surface-overlay")}>
        {!readOnly && card.status === "draft" && !fitHeld && card.channel !== "call_task" && !byHand ? (
          <Tooltip content={card.opened ? "Select to approve together" : "Open it first"}>
            <input type="checkbox" aria-label={`Select ${card.contact.name}`} className="size-3.5 shrink-0 accent-accent" checked={selected} disabled={!canTick} onChange={(event) => onTick(event.target.checked)} />
          </Tooltip>
        ) : (
          <span className="size-3.5 shrink-0" />
        )}
        {/* A div, not a button, so the name can be a real link inside it: a click on the name goes to the person's page and does not open the row. */}
        <div
          role="button"
          tabIndex={0}
          data-tour={tour}
          onClick={onToggle}
          onKeyDown={(event) => {
            if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) {
              event.preventDefault();
              onToggle();
            }
          }}
          aria-expanded={open}
          className="flex min-w-0 flex-1 cursor-pointer flex-wrap items-center gap-x-2 gap-y-0.5 text-left"
        >
          <Icon aria-hidden className="size-4 shrink-0 text-fg-muted" />
          <PersonLink id={card.contact.id} name={card.contact.name} linkedinUrl={card.contact.linkedin_url} className="font-medium break-words text-fg" />
          {card.contact.title ? <span className="min-w-0 text-sm break-words text-fg-muted">{card.contact.title}</span> : null}
          {card.account ? <span className="min-w-0 text-sm break-words text-fg-muted">· {card.account.name}</span> : null}
          <span className="flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
            <Tag>{card.channel_label}</Tag>
            {card.step_index ? <span>Step {card.step_index} of {card.step_total}</span> : card.channel === "reply_email" || card.channel === "reply_linkedin" ? null : <Tag color="purple">Signal touch</Tag>}
            {card.updated_with_signal ? <Tag color="purple">Updated with new signal</Tag> : null}
            {card.drafting ? <Badge tone="info">Being written</Badge> : null}
            {card.status === "draft" && card.channel !== "call_task" && card.body === null && !card.drafting ? <Badge tone="neutral">No draft yet</Badge> : null}
            {card.bounced ? <Badge tone="danger">Bounced</Badge> : card.error ? <Badge tone="warning">Needs you</Badge> : null}
            {fitHeld ? <Badge tone="warning">Held</Badge> : null}
            {noAddress ? (
              <Tooltip content="There's no LinkedIn profile on file for them, so Open link has nothing to open. Find it here, or open the card to paste it.">
                <Badge tone="warning">No LinkedIn address: add it</Badge>
              </Tooltip>
            ) : null}
            {salesNav ? (
              <Tooltip content="Their stored address is a Sales Navigator page, which LinkedIn reads can't be matched by. When you open their normal LinkedIn profile once, Watchtower links the two.">
                <Badge tone="warning">Sales Navigator address: open their profile once to link it</Badge>
              </Tooltip>
            ) : null}
            {card.send_after && !card.sent_at && (card.status === "approved" || card.status === "scheduled") ? <Badge tone="info">Scheduled</Badge> : null}
            {card.contact.email_check?.doubts?.length ? (
              <Tooltip content={card.contact.email_check.doubts.join(" ")}>
                <span>
                  <Badge tone="warning">Email may be wrong</Badge>
                </span>
              </Tooltip>
            ) : null}
            {card.watchtower ? (
              <Tooltip content={card.watchtower_detail ?? `Watchtower: ${card.watchtower}`}>
                <span>
                  <Badge tone={WATCHTOWER_TONE[card.watchtower] ?? "neutral"}>{card.watchtower}</Badge>
                </span>
              </Tooltip>
            ) : null}
            {/* The one honest Watchtower tag on a LinkedIn step (confirmed, waiting, on the rep's word, marked by the rep). */}
            <WatchtowerTagBadge item={card} now={now} />
            <span>{whenText(card, now)}</span>
            {card.watchtower === "Waiting" && card.watchtower_planned_at && theirClock(card.contact.timezone, new Date(card.watchtower_planned_at), false)?.afterHours ? (
              <Tooltip content={`That's ${theirClock(card.contact.timezone, new Date(card.watchtower_planned_at), false)?.time} for them, ${theirClock(card.contact.timezone)?.region}.`}>
                <span>
                  <Badge tone="warning">After their hours</Badge>
                </span>
              </Tooltip>
            ) : null}
          </span>
        </div>
        <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-fg-muted transition-transform", open && "rotate-180")} />
      </div>
      {!open && !readOnly ? <div className="px-3 pb-2 pl-9 empty:hidden"><AddressNeeded card={card} onChanged={onChanged} /></div> : null}
      {open && byHand ? <HandTouchPanel card={card} readOnly={readOnly} onDone={onDone} /> : null}
      {open && !byHand ? <DraftPanel card={card} readOnly={readOnly} onDone={onDone} onChanged={onChanged} onCall={onCall} watchtowerOn={watchtowerOn} watchtowerSends={watchtowerSends} verifyMarkSent={verifyMarkSent} /> : null}
    </li>
  );
}
