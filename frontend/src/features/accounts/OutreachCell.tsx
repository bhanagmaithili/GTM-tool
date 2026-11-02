import { Link } from "react-router-dom";

import { summaryLine } from "@/features/timeline/summaryLine";
import type { AccountListItem, AccountOutreach } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";
import { outreachOf, outreachWord } from "./outreach";

const WORD_STYLE = { late: "font-medium text-warning", on_time: "text-success", not_started: "text-fg-muted", finished: "text-fg-muted", none: "text-fg-subtle" };

/** The People tab's line, so the tooltip and the tab never disagree. */
function peopleLine(outreach: AccountOutreach): string {
  const { people, reached, positive, negative } = outreach;
  return summaryLine({ people, reached, positive, negative, no_reply: reached - positive - negative, positive_touches: [] });
}

function hintFor(outreach: AccountOutreach): string {
  if (outreach.status === "none") return peopleLine(outreach);
  const pace = outreach.status === "late" ? (outreach.late_detail ?? "Past due by more than a working day") : outreach.status === "on_time" ? "Nothing overdue" : outreach.status === "not_started" ? "In a campaign, with nothing done yet" : "Nobody's campaign is still running";
  return `${pace}. ${peopleLine(outreach)}`;
}

/** How the account's outreach is going, in a line: on time or late and touches done of the total, or with no campaign when it was last touched and who's been reached, then how people answered. */
export function OutreachCell({ account, from }: { account: AccountListItem; from?: string }) {
  const outreach = outreachOf(account);
  const touched = account.last_touch_at ? formatRelative(account.last_touch_at) : null;
  if (!outreach || (outreach.status === "none" && !outreach.reached)) {
    return <span className="whitespace-nowrap text-fg-subtle">No campaign · {touched ?? "never touched"}</span>;
  }
  const progress = outreach.status === "none" ? [touched, `${formatNumber(outreach.reached)} reached`].filter(Boolean).join(" · ") : `${formatNumber(outreach.done)} of ${formatNumber(outreach.total)}`;
  return (
    <Tooltip content={`${hintFor(outreach)}. Open to see each person's touches.`}>
      <Link to={`/accounts/${account.id}?tab=prospects`} state={{ from }} onClick={(event) => event.stopPropagation()} className="flex items-baseline gap-1.5 whitespace-nowrap hover:underline">
        <span className={cn(WORD_STYLE[outreach.status])}>{outreachWord(outreach)}</span>
        <span className="text-fg-muted tabular-nums">· {progress}</span>
        {outreach.positive ? <span className="text-success tabular-nums">· {formatNumber(outreach.positive)} positive</span> : null}
        {outreach.negative ? <span className="text-danger tabular-nums">· {formatNumber(outreach.negative)} negative</span> : null}
      </Link>
    </Tooltip>
  );
}
