import type { RowAction } from "@/shared/api/generated/model";

/** Where Take action opens: the exact task in My day, or the exact piece in Review & send with the control to act on. Never a list. */
export function takeActionPath(action: RowAction): string {
  if (action.target === "task" && action.task_id) return `/marketing/my-day?task=${action.task_id}`;
  const params = new URLSearchParams({ piece: action.piece_id ?? "" });
  if (action.focus) params.set("focus", action.focus);
  return `/marketing/review-send?${params.toString()}`;
}

export const CONTROL_PANEL_PATH = "/marketing/control/overview";
export const APPROVAL_SETTINGS_PATH = "/marketing/pieces?dialog=approvals";
