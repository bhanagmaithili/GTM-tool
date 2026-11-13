import type { ReviewPage } from "@/shared/api/generated/model";
import type { NavSection } from "@/shared/ui";

/** The sections of this page that have something in them, with how many things are in each. A pause of one campaign is here, near the end, as on the page. An account's pause or hold is not: once Annie approves it is decided, and until then it waits at the bottom, uncounted. */
export function reviewSections(data: ReviewPage, confirming = 0): NavSection[] {
  return [
    { key: "decisions", label: "Reply decisions", count: data.reply_decisions.length, anchor: "review-decisions" },
    { key: "starts", label: "Campaign starts", count: data.starts.length, anchor: "review-starts" },
    { key: "fit", label: "Fit accounts", count: (data.fit_accounts ?? []).length, anchor: "review-fit" },
    { key: "needs-you", label: "Needs you", count: (data.needs_you ?? []).length, urgent: true, anchor: "review-needs-you-section" },
    { key: "replies", label: "Replies", count: data.replies.length, anchor: "review-replies-section" },
    { key: "due-today", label: "Due today", count: data.due_today.length, anchor: "review-due-today-section" },
    { key: "overdue", label: "Overdue", count: data.overdue.length, urgent: true, anchor: "review-overdue-section" },
    { key: "finished", label: "Finished campaigns", count: data.finished.length, anchor: "review-finished" },
    { key: "approved", label: "Approved", count: data.approved.length, anchor: "review-approved-section" },
    { key: "watchtower", label: "Watchtower", count: (data.waiting_for_watchtower ?? []).length + confirming, anchor: "review-watchtower-section" },
    { key: "upcoming", label: "Upcoming", count: data.upcoming.length, anchor: "review-upcoming-section" },
    { key: "sent-today", label: "Sent today", count: data.sent_today.length, anchor: "review-sent-today-section" },
    { key: "paused", label: "Paused", count: data.paused.filter((row) => row.scope !== "account").length, anchor: "review-paused" },
  ];
}
