/*
 * Hand-written mirror of GET /marketing/my-day (X-11 contract). Field names are exactly the server's.
 * Replace with the generated model after the next API regenerate.
 */
export type MyDayTab = "my_day" | "upcoming" | "done" | "team";
export type MyDayGroup = "overdue" | "today" | "this_week" | "later";
export type MyDayTag = "london_event" | "review" | "lead" | "audit_finding" | "measure" | "task";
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
}

export interface MyDayCounts {
  overdue: number;
  today: number;
  this_week: number;
  later: number;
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
  waiting_approval: number;
}

export interface MyDayAnswer {
  tab: string;
  today: string;
  counts: MyDayCounts;
  tags: MyDayTagCount[];
  items: MyDayItem[];
  team: MyDayTeamRow[] | null;
}
