import { Link } from "react-router-dom";

import { Tag } from "@/shared/ui";
import type { MyDayItem } from "./types";

/** Where a row opens: the task sheet, the piece page, the event page or the audit finding. */
export function openTarget(item: MyDayItem): string {
  if (item.link?.startsWith("/")) return item.link; // a grouped to-do (a channel's backlog tab) or a draft opens where the work is done; only an in-app path is followed
  if (item.open_as === "piece") return `/marketing/pieces/${item.open_id}`; // only when the backend sent no link; the piece page is where it is read, edited or approved
  if (item.open_as === "event") return `/events/${item.open_id}`;
  if (item.open_as === "finding") return item.task_id ? `/marketing/my-day?tab=my_day&task=${item.task_id}` : "/marketing/control/overview";
  return `/marketing/my-day?tab=my_day&task=${item.open_id}`;
}

const COLORS: Record<string, "gray" | "amber" | "blue" | "green" | "purple"> = {
  london_event: "purple",
  review: "blue",
  planning: "amber",
  lead: "green",
  audit_finding: "amber",
  measure: "gray",
  task: "gray",
};

export function chipText(item: MyDayItem): string {
  return item.tag === "london_event" && item.event_name ? `${item.tag_label} · ${item.event_name}` : item.tag_label;
}

function dueText(due: string | null): string {
  if (!due) return "No date";
  const [y, m, d] = due.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

export function MyDayRow({ item }: { item: MyDayItem }) {
  return (
    <li>
      <Link to={openTarget(item)} className="flex flex-col gap-1 px-4 py-2.5 text-sm hover:bg-surface-raised sm:flex-row sm:items-center sm:gap-3">
        <span className="min-w-0 sm:flex-1">
          <span className="block font-medium">{item.title}</span>
          {item.reason ? <span className="block text-xs text-fg-muted">{item.reason}</span> : null}
        </span>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Tag color={COLORS[item.tag] ?? "gray"}>{chipText(item)}</Tag>
          <span className="text-xs text-fg-muted">{item.owner_name ?? "Nobody yet"}</span>
          <span className="text-xs tabular-nums text-fg-muted">{dueText(item.due_on)}</span>
        </span>
      </Link>
    </li>
  );
}
