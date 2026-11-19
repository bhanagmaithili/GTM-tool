import { ClipboardCheck } from "lucide-react";

import { ZippyMark } from "@/features/zippy/ZippyMark";
import { PrimaryLink, type RowParts } from "./shared";
import type { ItemOf } from "../types";

type Approval = ItemOf<"deal_drafts" | "campaign_steps" | "pricing" | "research" | "partner_research" | "backlog" | "agency" | "older" | "pauses_review" | "prospects_review" | "to_fix">;

const PENDING_PROSPECTS = "/prospects?prospect_status=pending_review&mine=0";
const mark = <ZippyMark className="size-4" />;
const clipboard = <ClipboardCheck />;

const review = (to: string, tour?: string, label = "Review") => (ink: "primary" | "secondary") => (
  <PrimaryLink to={to} ink={ink} tour={tour}>
    {label}
  </PrimaryLink>
);

/** Every approval goes through the page that shows the whole draft, or the whole account: none of these acts from here. */
export function approveParts(item: Approval): RowParts {
  const { kind } = item;
  if (kind === "deal_drafts") {
    const n = item.source.count;
    return { kind, mark, title: `${n} deal ${n === 1 ? "draft" : "drafts"} to approve`, subtitle: "Read each one before it goes", agent: "Deal Assistant", href: "/review-send?tab=cycle", primary: review("/review-send?tab=cycle"), label: `${n} deal drafts to approve on Review and send` };
  }
  if (kind === "campaign_steps") {
    const n = item.source.count;
    return { kind, mark, title: `${n} campaign ${n === 1 ? "item" : "items"} to approve`, subtitle: "Drafts due today and campaign decisions", agent: "Outreach Drafter", href: "/review-send", primary: review("/review-send"), label: `${n} campaign items to approve on Review and send` };
  }
  if (kind === "pricing") {
    const deal = item.source.record?.name ?? item.source.title;
    return { kind, mark: clipboard, title: `Pricing to approve · ${deal}`, subtitle: item.source.body ?? undefined, href: "/review-send?tab=cycle", primary: review("/review-send?tab=cycle"), label: `Pricing to approve on ${deal}` };
  }
  if (kind === "research") {
    const { total, motions, resubmitted } = item.source;
    const parts = [...motions.map((m) => `${m.motion} ${m.pending}`), resubmitted ? `${resubmitted} resubmitted` : null].filter(Boolean);
    return { kind, mark, title: `Account Research · ${total} to review`, subtitle: parts.join(" · "), agent: "Sourcing", href: "/sales-sourcing", primary: review("/sales-sourcing"), label: `${total} accounts to review on Account Research` };
  }
  if (kind === "partner_research") {
    return { kind, mark, title: `Partner accounts · ${item.source.count} to review`, agent: "Sourcing", href: "/partner-sourcing", primary: review("/partner-sourcing"), label: `${item.source.count} partner accounts to review` };
  }
  if (kind === "backlog") {
    const { unassigned, thin } = item.source;
    return {
      kind,
      mark: clipboard,
      title: `Backlog · ${unassigned} ${unassigned === 1 ? "account" : "accounts"} to assign`,
      subtitle: thin ? `${thin} thin ${thin === 1 ? "account needs" : "accounts need"} contacts` : undefined,
      href: "/sales-sourcing?tab=backlog",
      primary: review("/sales-sourcing?tab=backlog", undefined, "Assign"),
      label: `${unassigned} backlog accounts to assign`,
    };
  }
  if (kind === "agency") {
    const { count, withComments } = item.source;
    return { kind, mark: clipboard, title: `Agency accounts · ${count} to triage`, subtitle: withComments ? `${withComments} with comments waiting` : undefined, href: "/sales-sourcing", primary: review("/sales-sourcing"), label: `${count} agency accounts to triage` };
  }
  if (kind === "prospects_review") {
    const { count, mine } = item.source;
    const words = `${count} ${count === 1 ? "prospect" : "prospects"} waiting for review`;
    // Spec 51.4: the server counts and lists only the prospects this person decides.
    return { kind, mark: clipboard, title: words, subtitle: mine ? "Yours to decide: they get no campaign drafts until you say yes" : "On accounts nobody owns yet: review them before you assign", href: PENDING_PROSPECTS, primary: review(PENDING_PROSPECTS), label: words };
  }
  if (kind === "to_fix") {
    const { title, subtitle, to, action } = item.source;
    return { kind, mark: clipboard, title, subtitle, href: to, primary: review(to, undefined, action), label: title };
  }
  if (kind === "pauses_review") {
    const words = `${item.source.count} ${item.source.count === 1 ? "pause" : "pauses"} to review`;
    return { kind, mark: clipboard, title: `Pauses · ${item.source.count} to review`, subtitle: "Reps paused these campaigns. Approve keeps them paused; Send back carries them on.", href: "/sales-sourcing?motion=pauses", primary: review("/sales-sourcing?motion=pauses"), label: words };
  }
  return { kind, mark: clipboard, title: `Older accounts · ${item.source.count} to review`, href: "/sales-sourcing?motion=older", primary: review("/sales-sourcing?motion=older"), label: `${item.source.count} older accounts to review` };
}
