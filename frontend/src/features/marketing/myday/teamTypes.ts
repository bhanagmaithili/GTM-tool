import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import { myDayUrl } from "./useMarketingMyDay";
import type { MyDayStaleApproval, MyDayTab } from "./types";
import { viewerZone } from "../review/utcTime";

// Hand-written from the X-11 contract (GET /marketing/my-day). Swap for the generated client once it is regenerated.
export type { MyDayStaleApproval, MyDayTab };

export interface DoneItem {
  key: string;
  source_kind: string;
  source_id: string;
  title: string;
  owner_name: string | null;
  due_on: string | null;
  tag: string;
  tag_label: string;
  event_name: string | null;
  status: string;
  open_as: "task" | "piece" | "event" | "finding";
  open_id: string;
  task_id: string | null;
}

export interface TeamRow {
  user_id: string;
  name: string;
  open: number;
  overdue: number;
  /** Their own tasks awaiting approval. */
  waiting_approval: number;
  /** Approvals waiting on them. */
  approvals_waiting: number;
}

export interface MyDayTabAnswer {
  tab: string;
  today: string;
  items: DoneItem[];
  team: TeamRow[] | null;
  stale_approvals?: MyDayStaleApproval[] | null;
}

const MINUTE = 60_000;
const TZ = viewerZone();

/** One tab of the Marketing My day, for the two tabs this file's components draw (Done and Team). */
export function useMyDayTab(tab: "done" | "team") {
  return useQuery({
    queryKey: ["marketing-my-day", tab, TZ],
    staleTime: MINUTE,
    queryFn: () => apiFetch<MyDayTabAnswer>(myDayUrl(tab, TZ)),
  });
}

/** Team table order: most overdue first, then most open, then name. */
export const byOverdue = (rows: TeamRow[]): TeamRow[] => [...rows].sort((a, b) => b.overdue - a.overdue || b.open - a.open || a.name.localeCompare(b.name));
