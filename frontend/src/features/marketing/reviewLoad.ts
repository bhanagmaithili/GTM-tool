import type { ReviewLoadRow } from "@/shared/api/generated/model";

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/** The day wanted as YYYY-MM-DD, `offset` weeks from today (the endpoint snaps it to its Monday-Sunday week). */
export const weekDay = (offset: number, now = new Date()) => new Date(now.getTime() + offset * WEEK_MS).toISOString().slice(0, 10);

export const rowLabel = (row: ReviewLoadRow) => [row.program, row.channel].filter(Boolean).join(" · ") || "No channel";
