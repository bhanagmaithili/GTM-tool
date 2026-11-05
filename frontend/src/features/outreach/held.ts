import type { DraftCard } from "@/shared/api/generated/model";

/**
 * Held for Not a fit or a rejected person (fit_hold), however it got there: held at send time, or a draft the page marks before
 * anyone approves it. The card's actions (Pause only) and the row's Held badge both read this, so they never disagree.
 */
export const isHeld = (card: Pick<DraftCard, "status" | "reason_code">): boolean => card.status === "held" || card.reason_code === "not_a_fit";
