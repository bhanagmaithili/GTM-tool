import { Link } from "react-router-dom";

import type { AccountListItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";
import { outreachOf, outreachWord } from "./outreach";

const WORD_STYLE = { late: "font-medium text-warning", on_time: "text-success", not_started: "text-fg-muted", finished: "text-fg-muted", none: "text-fg-subtle" };

/** How the account's campaign is going, in a line: on time or late, touches done of the total, and how people answered. */
export function OutreachCell({ account, from }: { account: AccountListItem; from?: string }) {
  const outreach = outreachOf(account);
  if (!outreach || outreach.status === "none") {
    return <span className="whitespace-nowrap text-fg-subtle">No campaign · {account.last_touch_at ? formatRelative(account.last_touch_at) : "never touched"}</span>;
  }
  const hint = outreach.status === "late" ? (outreach.late_detail ?? "Past due by more than a working day") : outreach.status === "on_time" ? "Nothing overdue" : outreach.status === "not_started" ? "In a campaign, with nothing done yet" : "Nobody's campaign is still running";
  return (
    <Tooltip content={`${hint}. Open to see each person's touches.`}>
      <Link to={`/accounts/${account.id}?tab=prospects`} state={{ from }} onClick={(event) => event.stopPropagation()} className="flex items-baseline gap-1.5 whitespace-nowrap hover:underline">
        <span className={cn(WORD_STYLE[outreach.status])}>{outreachWord(outreach)}</span>
        <span className="text-fg-muted tabular-nums">
          · {formatNumber(outreach.done)} of {formatNumber(outreach.total)}
        </span>
        {outreach.positive ? <span className="text-success tabular-nums">· {formatNumber(outreach.positive)} positive</span> : null}
        {outreach.negative ? <span className="text-danger tabular-nums">· {formatNumber(outreach.negative)} negative</span> : null}
      </Link>
    </Tooltip>
  );
}
