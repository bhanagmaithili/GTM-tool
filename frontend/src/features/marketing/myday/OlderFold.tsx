import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useTaskActions } from "@/features/tasks/useTaskActions";
import { Button } from "@/shared/ui";
import { openTarget } from "./MyDayRow";
import type { MyDayItem } from "./types";

export const OLDER_DAYS = 7;
const DAY_MS = 86_400_000;

const dayOf = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
};

/** A task (not a piece or an event) that has been overdue for more than a week: it folds into the one "Older than a week" line. */
export function isOlder(item: MyDayItem, today: string): boolean {
  return item.group === "overdue" && !!item.task_id && item.source_kind !== "review_piece" && !!item.due_on && (dayOf(today) - dayOf(item.due_on)) / DAY_MS > OLDER_DAYS;
}

/** ONE line for the tasks overdue by more than a week. It opens to the list, each with a Close button (the same Mark done the drawer has). */
export function OlderFold({ rows }: { rows: MyDayItem[] }) {
  const [open, setOpen] = useState(false);
  const actions = useTaskActions();
  if (!rows.length) return null;
  return (
    <li>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm text-fg-muted hover:bg-surface-raised">
        {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        Older than a week: {rows.length} {rows.length === 1 ? "task" : "tasks"}, most look finished. Review and close.
      </button>
      {open ? (
        <ul className="divide-y divide-line-subtle border-t border-line-subtle">
          {rows.map((item) => (
            <li key={item.key} className="flex items-center gap-3 px-4 py-2 text-sm">
              <Link to={openTarget(item)} className="min-w-0 flex-1 truncate hover:underline">
                {item.title}
              </Link>
              <span className="text-xs tabular-nums text-fg-muted">{item.due_on}</span>
              <Button size="sm" onClick={() => item.task_id && void actions.complete(item.task_id)}>
                Close
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}
