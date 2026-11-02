import { Link } from "react-router-dom";

import type { PersonPace, PersonTouches } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDate } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";
import { paceAction, paceWord, type PaceViewer } from "./personPace";

const WORD_STYLE: Record<PersonPace["state"], string> = {
  late: "font-medium text-warning",
  on_time: "text-success",
  not_started: "text-fg-muted",
  positive: "font-medium text-success",
  negative: "font-medium text-danger",
  replied: "font-medium text-fg",
  bounced: "font-medium text-danger",
  meeting: "font-medium text-tag-blue-fg",
  paused: "text-fg-muted",
  finished: "text-fg-muted",
  none: "text-fg-subtle",
};

/** How it's going with one person, and a link straight to what's waiting on the rep. */
export function PersonPaceCell({ row, back, viewer }: { row: PersonTouches | undefined; back?: object; viewer: PaceViewer }) {
  if (!row) return null;
  const { pace } = row;
  const action = paceAction(pace, row.prospect_id, viewer);
  const step = pace.step;
  const where = step ? [`Step ${step.number}${step.of ? ` of ${step.of}` : ""}`, step.name, step.due_at ? `due ${formatDate(step.due_at)}` : null].filter(Boolean).join(", ") : null;
  return (
    <span className="flex flex-col gap-0.5 whitespace-nowrap">
      <span className={cn("text-sm", WORD_STYLE[pace.state])}>{paceWord(pace)}</span>
      {action ? (
        <Tooltip content={pace.act === "step" && where ? where : "In this person's activity"}>
          <Link to={action.to} state={back} onClick={(event) => event.stopPropagation()} className="text-xs text-accent hover:underline">
            {action.label} →
          </Link>
        </Tooltip>
      ) : null}
    </span>
  );
}
