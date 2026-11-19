import { BriefcaseBusiness, Mail, Phone } from "lucide-react";

import { SetOwner } from "@/features/dealcycle/SetOwner";
import { replySubject } from "@/features/reach/reach";
import { ZippyMark } from "@/features/zippy/ZippyMark";
import { formatDate, formatRelative, humanize } from "@/shared/lib/format";
import { Button, MenuItem, type TagColor } from "@/shared/ui";
import { ladderNote } from "../dealRows";
import { dealHref } from "./rowText";
import { MenuLink, PrimaryLink, type RowContext, type RowParts } from "./shared";
import type { ItemOf } from "../types";

type Decision = ItemOf<"qualify" | "reply" | "suggestion" | "intent" | "escalation">;

const mark = <ZippyMark className="size-4" />;

const INTENT_TAG: Record<string, { label: string; color: TagColor }> = {
  deal_risk: { label: "Deal risk", color: "amber" },
  champion_moved: { label: "Champion moved", color: "amber" },
  buying_signal: { label: "Buying signal", color: "green" },
  deal_acceleration: { label: "Accelerating", color: "green" },
};

const shortDate = (at: Date) => at.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

function qualifyParts(item: ItemOf<"qualify">, ctx: RowContext): RowParts {
  const row = item.source;
  const first = row.firstMeeting;
  return {
    kind: "qualify",
    mark,
    title: `Qualified or not? · ${row.dealName}`,
    href: row.dealId ? dealHref(row.dealId) : first ? `/meetings/${first.meeting_id}` : undefined,
    subtitle: first ? [`Demo done ${formatDate(first.at)}`, first.motion].filter(Boolean).join(" · ") : undefined,
    agent: "Deal Assistant",
    due: item.dueAt ? (row.overdue ? { label: ladderNote(item.dueAt, ctx.now), late: true } : { label: `due ${shortDate(item.dueAt)}` }) : undefined,
    primary: (ink) => (
      <Button size="sm" variant={ink} onClick={() => ctx.openQualify(row)}>
        Decide
      </Button>
    ),
    menu: row.dealId ? <MenuLink to={dealHref(row.dealId)}>Open deal</MenuLink> : undefined,
    label: `Qualified decision for ${row.dealName}${item.dueAt ? `, due ${shortDate(item.dueAt)}` : ""}`,
  };
}

function replyParts(item: ItemOf<"reply">, ctx: RowContext): RowParts {
  const reply = item.source;
  const person = reply.prospect;
  const said = reply.summary ?? reply.subject ?? reply.snippet ?? undefined;
  return {
    kind: "reply",
    mark,
    title: `${person.name} replied`,
    href: `/prospects/${person.id}`,
    subtitle: [said, reply.on_review_send ? "campaign held" : null].filter(Boolean).join(" · "),
    tag: reply.category ? { label: humanize(reply.category), color: "gray" } : undefined,
    agent: "Reply Agent",
    due: { label: formatRelative(reply.at, ctx.now) },
    primary: (ink) =>
      reply.on_review_send ? (
        <PrimaryLink to="/review-send" ink={ink}>
          Decide
        </PrimaryLink>
      ) : person.email ? (
        <Button
          size="sm"
          variant={ink}
          onClick={() => ctx.email({ prospectId: person.id, name: person.name, to: person.email, reply: true, said: reply.snippet, subject: replySubject(reply.subject), threadId: reply.thread_id, inReplyTo: reply.message_id })}
        >
          <Mail /> Reply
        </Button>
      ) : (
        <PrimaryLink to={`/prospects/${person.id}`} ink={ink}>
          Open
        </PrimaryLink>
      ),
    menu: (
      <>
        {person.phone ? (
          <MenuItem onSelect={() => ctx.call({ prospectId: person.id, name: person.name, phone: person.phone })}>
            <Phone /> Call
          </MenuItem>
        ) : null}
        <MenuLink to={`/prospects/${person.id}`}>Open prospect</MenuLink>
      </>
    ),
    label: `${person.name} replied${reply.category ? `, ${humanize(reply.category)}` : ""}`,
  };
}

function suggestionParts(item: ItemOf<"suggestion">, ctx: RowContext): RowParts {
  const s = item.source;
  return {
    kind: "suggestion",
    mark: <BriefcaseBusiness />,
    title: s.title,
    href: s.prospect_id ? `/prospects/${s.prospect_id}` : undefined,
    subtitle: s.body ?? undefined,
    due: { label: formatRelative(s.at, ctx.now) },
    primary: (ink) => (
      <Button size="sm" variant={ink} onClick={() => ctx.acceptSuggestion(s.notification_id, Boolean(s.has_open_deal))}>
        {s.has_open_deal ? "Open the deal" : "Create the deal"}
      </Button>
    ),
    menu: <MenuItem onSelect={() => ctx.dismissSuggestion(s.notification_id)}>Not now</MenuItem>,
    label: s.title,
  };
}

function intentParts(item: ItemOf<"intent">, ctx: RowContext): RowParts {
  const alert = item.source;
  const title = [alert.deal_name, alert.title].filter(Boolean).join(" · ");
  return {
    kind: "intent",
    mark,
    title,
    href: alert.deal_id ? dealHref(alert.deal_id) : undefined,
    subtitle: alert.suggested_next_step ? `Next: ${alert.suggested_next_step}` : (alert.why_now ?? undefined),
    tag: INTENT_TAG[alert.kind ?? ""],
    agent: "Intent",
    primary: (ink) => (
      <Button size="sm" variant={ink} data-tour="intent-review" onClick={() => ctx.openIntent([alert])}>
        Review
      </Button>
    ),
    menu: (
      <>
        <MenuItem onSelect={() => ctx.snoozeAlert(alert.id)}>Snooze 1 week</MenuItem>
        <MenuItem onSelect={() => ctx.resolveAlert(alert.id)}>Resolve</MenuItem>
        {alert.deal_id ? <MenuLink to={dealHref(alert.deal_id)}>Open deal</MenuLink> : null}
      </>
    ),
    label: title,
  };
}

function escalationParts(item: ItemOf<"escalation">, ctx: RowContext): RowParts {
  const bell = item.source.item;
  const review = item.source.review;
  const title = bell?.title.replace(/^Escalation:\s*/, "") ?? [review?.deal_name, review?.text].filter(Boolean).join(" · ");
  const dealId = item.dealId;
  return {
    kind: "escalation",
    mark: <BriefcaseBusiness />,
    title,
    href: dealId ? dealHref(dealId) : undefined,
    subtitle: bell?.body ?? (review ? `${review.owner?.name ?? "No owner"} · ${review.days} days` : undefined),
    primary: dealId
      ? (ink) =>
          review && !review.owner ? (
            <SetOwner dealId={dealId} dealName={review.deal_name} variant={ink} />
          ) : (
            <Button size="sm" variant={ink} onClick={() => ctx.askUpdate(dealId)}>
              Ask for update
            </Button>
          )
      : undefined,
    menu: dealId ? <MenuLink to={dealHref(dealId)}>Open deal</MenuLink> : undefined,
    label: `Escalation: ${title}`,
  };
}

export function decideParts(item: Decision, ctx: RowContext): RowParts {
  if (item.kind === "qualify") return qualifyParts(item, ctx);
  if (item.kind === "reply") return replyParts(item, ctx);
  if (item.kind === "suggestion") return suggestionParts(item, ctx);
  if (item.kind === "intent") return intentParts(item, ctx);
  return escalationParts(item, ctx);
}
