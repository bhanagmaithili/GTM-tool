import { Link } from "react-router-dom";

import type { InboundLead } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, Tag } from "@/shared/ui";
import { attributionChips, attributionOf } from "./attribution";
import { leadName, leadOrigin } from "./leads";

function Match({ lead }: { lead: InboundLead }) {
  if (lead.prospect) {
    return (
      <Link to={`/prospects/${lead.prospect.id}`}>
        <Tag color="amber">{lead.status === "accepted" ? `Prospect: ${lead.prospect.name}` : `Already a prospect: ${lead.prospect.name}`}</Tag>
      </Link>
    );
  }
  if (lead.account) {
    return (
      <Link to={`/accounts/${lead.account.id}`}>
        <Tag color={lead.account.marketing ? "green" : "blue"}>
          {lead.account.name}
          {lead.account.owner ? ` · ${lead.account.owner}` : ""}
          {lead.account.marketing ? "" : " · sales account"}
        </Tag>
      </Link>
    );
  }
  return lead.status === "pending" ? <Tag color="gray">New company</Tag> : null;
}

function outcome(lead: InboundLead, now: Date): string | null {
  const by = lead.decided_by ? ` by ${lead.decided_by.name}` : "";
  const when = lead.decided_at ? `, ${formatRelative(lead.decided_at, now)}` : "";
  if (lead.status === "accepted") return `Accepted${by}${when}`;
  if (lead.status === "rejected") return `Rejected${by}${when}${lead.reason ? `: ${lead.reason}` : ""}`;
  if (lead.status === "duplicate") return `Duplicate${by}${when}${lead.reason ? `: ${lead.reason}` : ""}`;
  if (lead.status === "test") return "A test entry from the workspace's own domain";
  if (lead.status === "marketing_lead") return `Accepted as a marketing lead${when}`;
  if (lead.status === "converted") return `Converted to a sales account${when}`;
  if (lead.status === "not_a_fit") return `Not a fit${when}${lead.reason ? `: ${lead.reason}` : ""}`;
  return null;
}

/** One lead: who, from where, what it matches in the CRM, and what to do with it. */
export function LeadRow({ lead, now, canTriage, on }: { lead: InboundLead; now: Date; canTriage: boolean; on: (action: "accept" | "reject" | "duplicate" | "reopen" | "history" | "overturn") => void }) {
  const from = [...leadOrigin(lead), formatRelative(lead.received_at, now)];
  const result = outcome(lead, now);
  const chips = attributionChips(attributionOf(lead));
  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium text-fg">{leadName(lead)}</span>
          {lead.title ? <span className="text-fg-muted">{lead.title}</span> : null}
          <Match lead={lead} />
        </div>
        <p className="truncate text-xs text-fg-muted">{[lead.email, lead.company_name ?? lead.domain, lead.phone, lead.country].filter(Boolean).join(" · ")}</p>
        <p className="truncate text-xs text-fg-subtle">{from.filter(Boolean).join(" · ")}</p>
        {chips.length ? (
          <div className="flex flex-wrap items-center gap-1" aria-label="Attribution">
            {chips.map((chip, index) => (
              <Tag key={`${chip}-${index}`} color="gray">
                {chip}
              </Tag>
            ))}
          </div>
        ) : null}
        {lead.message ? <p className="line-clamp-2 text-xs text-fg">“{lead.message}”</p> : null}
        {result ? <p className="text-xs text-fg-muted">{result}</p> : null}
      </div>
      <div className="flex shrink-0 flex-wrap gap-1.5">
        <Button size="sm" variant="ghost" onClick={() => on("history")}>
          History
        </Button>
        {canTriage ? (
          <>
          {lead.status === "pending" ? (
            <>
              <Button size="sm" variant="primary" onClick={() => on("accept")}>
                {lead.prospect ? "Review" : "Accept"}
              </Button>
              <Button size="sm" onClick={() => on("reject")}>
                Reject
              </Button>
              {lead.prospect ? (
                <Button size="sm" variant="ghost" onClick={() => on("duplicate")}>
                  Duplicate
                </Button>
              ) : null}
            </>
          ) : lead.status === "not_a_fit" ? (
            <Button size="sm" variant="primary" onClick={() => on("overturn")}>
              Overturn
            </Button>
          ) : !["accepted", "marketing_lead", "converted"].includes(lead.status) ? (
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
