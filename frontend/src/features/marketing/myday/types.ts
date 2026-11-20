/*
 * Hand-written mirror of GET /marketing/my-day (X-11 contract). Field names are exactly the server's.
 * Replace with the generated model after the next API regenerate.
 */
export type MyDayTab = "my_day" | "upcoming" | "done" | "team";
export type MyDayGroup = "overdue" | "today" | "this_week" | "later" | "no_date";
export type MyDayTag = "london_event" | "review" | "planning" | "lead" | "audit_finding" | "measure" | "task";
export type MyDayOpenAs = "task" | "piece" | "event" | "finding";

export interface MyDayItem {
  key: string;
  source_kind: string;
  source_id: string;
  title: string;
  owner_id: string | null;
  owner_name: string | null;
  due_on: string | null;
  group: MyDayGroup;
  tag: MyDayTag;
  tag_label: string;
  event_name: string | null;
  status: string;
  open_as: MyDayOpenAs;
  open_id: string;
  task_id: string | null;
  /** Where the item is worked on (a backlog channel and tab, or a piece in Review & send): the row opens this first. */
  link?: string | null;
  /** One line under the title, from the item's kind (why it is here, what happens next). */
  reason?: string | null;
}

export interface MyDayCounts {
  overdue: number;
  today: number;
  this_week: number;
  later: number;
  no_date: number;
  /** Pieces whose current step is the person's: the same number as Review & send's To approve tab. */
  to_approve?: number;
  open: number;
}

export interface MyDayTagCount {
  tag: MyDayTag;
  label: string;
  n: number;
}

export interface MyDayTeamRow {
  user_id: string;
  name: string;
  open: number;
  overdue: number;
  /** The person's own tasks at needs_approval. */
  waiting_approval: number;
  /** Approvals waiting ON the person (pieces in review and tasks at needs_approval where they are the approver). */
  approvals_waiting: number;
}

export interface MyDayStaleApproval {
  key: string;
  title: string;
  owner_id: string | null;
  owner_name: string | null;
  approver_id: string | null;
  approver_name: string | null;
  waiting_since: string;
  open_as: "task" | "piece";
  open_id: string;
}

export interface MyDayAnswer {
  tab: string;
  today: string;
  counts: MyDayCounts;
  tags: MyDayTagCount[];
  items: MyDayItem[];
  team: MyDayTeamRow[] | null;
  stale_approvals: MyDayStaleApproval[] | null;
}
