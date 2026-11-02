import type { FeedbackItemStatus } from "@/shared/api/generated/model";

export const STATUS_LABEL: Record<FeedbackItemStatus, string> = { new: "New", in_progress: "In progress", done: "Done" };
