import { Link } from "react-router-dom";

import type { InboundLead } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, Tag } from "@/shared/ui";
import { attributionChips, attributionOf, channelOf, pageCameFrom } from "./attribution";
import { closedLine, holders, TAG_LABEL, type TabLead } from "./inboxTabs";
import { leadName, leadOrigin } from "./leads";
import { canMoveSide, importanceTag, partnerFitLabel, sideLabel, type SidedLead } from "./side";

export type LeadAction = "accept" | "reject" | "duplicate" | "reopen" | "history" | "side" | "activate";

/** Which side the lead is on, with its motion; whether it could also be a partner; how good a partner it looks; and that no one has acted in 24 hours. */
function SideTags({ lead }: { lead: SidedLead }) {
  const label = sideLabel(lead);
  const importance = importanceTag(lead.importance);
  return (
    <>
      {importance ? <Tag color={importance.color} title={lead.importance_reason ?? undefined}>{importance.label}</Tag> : null}
      {importance && lead.importance_reason ? <span className="text-xs text-fg-muted">{lead.importance_reason}</span> : null}
      {label ? <Tag color={lead.side === "partnership" ? "purple" : lead.side === "unclear" ? "amber" : "blue"}>{label}</Tag> : null}
      {lead.also_partner ? <Tag color="amber">Could also be a partner</Tag> : null}
      {lead.side === "partnership" && lead.partner_fit ? <Tag color={lead.partner_fit === "strong" ? "green" : lead.partner_fit === "possible" ? "teal" : "gray"}>{partnerFitLabel[lead.partner_fit]}</Tag> : null}
      {lead.late ? <Tag color="red">Late: 24 hours, no one has acted</Tag> : null}
    </>
  );
}

const tab = { target: "_blank", rel: "noopener noreferrer" } as const;

/** What the lead matches in the CRM, with the account's status and any deal, each a link that opens in a new tab so the inbox is not lost. */
function Match({ lead }: { lead: InboundLead }) {
  const state = lead.state;
  const chips = state ? (
    <>
      {state.account_status_label ? <Tag color={state.dnd ? "red" : "gray"}>Account: {state.account_status_label}</Tag> : null}
      {(state.deals ?? []).map((deal) => (
        <Link key={deal.id} to={`/deals/${deal.id}`} {...tab} title={`Open ${deal.name}`}>
          <Tag color="purple">Deal: {deal.stage_label}{deal.owner ? ` · ${deal.owner}` : ""}</Tag>
        </Link>
      ))}
      {state.campaign ? <Tag color="amber">In outreach: {state.campaign}</Tag> : null}
      {state.blocker && !state.campaign && state.blocker.code !== "live_deal" ? <Tag color="amber">{state.blocker.words}</Tag> : null}
    </>
  ) : null;
  if (lead.prospect) {
    return (
      <>
        <Link to={`/prospects/${lead.prospect.id}`} {...tab} title={`Open ${lead.prospect.name}`}>
          <Tag color="amber">{lead.status === "accepted" ? `Prospect: ${lead.prospect.name}` : `Already a prospect: ${lead.prospect.name}`}</Tag>
        </Link>
        {lead.account ? (
          <Link to={`/accounts/${lead.account.id}`} {...tab} title={`Open ${lead.account.name}`}>
            <Tag color="blue">Open {lead.account.name}</Tag>
          </Link>
        ) : null}
        {chips}
      </>
    );
  }
  if (lead.account) {
    return (
      <>
        <Link to={`/accounts/${lead.account.id}`} {...tab} title={`Open ${lead.account.name}`}>
          <Tag color={lead.account.marketing ? "green" : "blue"}>
            {lead.account.name}
            {lead.account.owner ? ` · ${lead.account.owner}` : ""}
            {lead.account.marketing ? "" : " · sales account"}
          </Tag>
        </Link>
        {chips}
      </>
    );
  }
  return lead.status === "pending" ? <Tag color="gray">New company</Tag> : null;
}

function outcome(lead: InboundLead, now: Date): string | null {
  const by = lead.decided_by ? ` by ${lead.decided_by.name}` : "";
  const when = lead.decided_at ? `, ${formatRelative(lead.decided_at, now)}` : "";
  if (lead.status === "accepted") return `Accepted${by}${when}`;
  if (lead.status === "rejected") return `${closedLine(lead as TabLead)}${when}`;
  if (lead.status === "duplicate") return `Duplicate${by}${when}${lead.reason ? `: ${lead.reason}` : ""}`;
  if (lead.status === "test") return "A test entry from the workspace's own domain";
  if (lead.is_test) return `Test lead: it runs the whole flow and nothing is sent outside. Now: ${lead.status.replace(/_/g, " ")}`;
  if (lead.status === "marketing_lead") return `Accepted as a marketing lead${when}`;
  if (lead.status === "converted") return `Converted to a sales account${when}`;
  if (lead.status === "not_a_fit") return `${closedLine(lead as TabLead)}${when}`;
  return null;
}

/** One lead: who, from where, what it matches in the CRM, and what to do with it. */
export function LeadRow({ lead: base, now, canTriage, on, partner = false }: { lead: InboundLead; now: Date; canTriage: boolean; on: (action: LeadAction) => void; partner?: boolean }) {
  const lead = base as SidedLead & TabLead;
  const who = holders(lead);
  const from = [...leadOrigin(lead), formatRelative(lead.received_at, now)];
  const result = outcome(lead, now);
  const chips = attributionChips(attributionOf(lead));
  const channel = channelOf(attributionOf(lead));
  const page = pageCameFrom(attributionOf(lead));
  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium text-fg">{leadName(lead)}</span>
          {lead.title ? <span className="text-fg-muted">{lead.title}</span> : null}
          {lead.is_test ? <Tag color="gray">TEST</Tag> : null}
          {lead.tag ? <Tag color={lead.tag === "pending" ? "amber" : "green"} title={lead.tag_why ?? undefined}>{TAG_LABEL[lead.tag]}</Tag> : null}
          <Match lead={lead} />
          <SideTags lead={lead} />
        </div>
        {who ? <p className="text-xs font-medium text-fg" aria-label="Assigned to">{who}</p> : null}
        <p className="truncate text-xs text-fg-muted">{[lead.email, lead.company_name ?? lead.domain, lead.phone, lead.country].filter(Boolean).join(" · ")}</p>
        <p className="truncate text-xs text-fg-subtle">{from.filter(Boolean).join(" · ")}</p>
        {chips.length || channel ? (
          <div className="flex flex-wrap items-center gap-1" aria-label="Attribution">
            {channel ? <Tag color="green" title="The channel the CRM placed this lead in">{channel}</Tag> : null}
            {chips.map((chip, index) => (
              <Tag key={`${chip}-${index}`} color="gray">
                {chip}
              </Tag>
            ))}
          </div>
        ) : null}
        {page ? <p aria-label="Page the lead came from" className="min-w-0 break-words text-xs text-fg-muted">Came from the page {page}</p> : null}
        {lead.message ? <p className="line-clamp-2 text-xs text-fg">“{lead.message}”</p> : null}
        {lead.calculator?.length ? (
          <dl aria-label="ROI calculator" className="grid grid-cols-[auto_1fr] gap-x-2 text-xs">
            {lead.calculator.map((row) => (
              <div key={row.label} className="contents">
                <dt className="text-fg-muted">{row.label}</dt>
                <dd className="min-w-0 break-words text-fg">{row.value}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {result ? <p className="text-xs text-fg-muted">{result}</p> : null}
        {lead.side_set_by && lead.side ? <p className="text-xs text-fg-subtle">Side chosen by {lead.side_set_by.name}</p> : null}
      </div>
      <div className="flex shrink-0 flex-wrap gap-1.5">
        <Button size="sm" variant="ghost" onClick={() => on("history")}>
          History
        </Button>
        {lead.can_activate ? (
          <Button size="sm" variant="primary" onClick={() => on("activate")}>
            Approve account
          </Button>
        ) : null}
        {canTriage ? (
          <>
          {lead.status === "pending" ? (
            <>
              {canMoveSide(lead, canTriage) ? (
                <Button size="sm" variant={lead.side === "unclear" ? "secondary" : "ghost"} onClick={() => on("side")}>
                  {lead.side === "unclear" ? "Which side?" : "Change side"}
                </Button>
              ) : null}
              <Button size="sm" variant="primary" onClick={() => on("accept")}>
                {lead.prospect && !partner ? "Review" : "Accept"}
              </Button>
              <Button size="sm" onClick={() => on("reject")}>
                Not a fit
              </Button>
              {lead.prospect || partner ? (
                <Button size="sm" variant="ghost" onClick={() => on("duplicate")}>
                  Duplicate
                </Button>
              ) : null}
            </>
          ) : ["not_a_fit", "rejected"].includes(lead.status) ? (
            <Button size="sm" variant="primary" onClick={() => on("reopen")}>
              Reopen
            </Button>
          ) : lead.status === "duplicate" ? (
            <Button size="sm" variant="ghost" onClick={() => on("reopen")}>
              Back to the inbox
            </Button>
          ) : null}
          </>
        ) : null}
      </div>
    </li>
  );
}
