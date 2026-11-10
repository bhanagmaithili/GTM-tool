import type { AccountHoldView, PauseView } from "@/shared/api/generated/model";
import { AccountHolds } from "./AccountHolds";
import { PausedCampaigns } from "./PausedCampaigns";

const waiting = <T extends { review_status?: string | null }>(rows: T[]) => rows.filter((row) => row.review_status === "pending");

/** Pause account is one decision for the whole account. Pausing one campaign is a person's own, and stays in Paused. */
const ofAccount = (row: PauseView) => row.scope === "account";

/** The pauses that stay in the Paused list: one campaign each. An account's, and every account hold, is decided by Annie, and never shown there. */
export const personalPauses = (paused: PauseView[]): PauseView[] => paused.filter((row) => !ofAccount(row));

/** How many pauses and holds of an account are still waiting for Annie. */
export const waitingForReview = (paused: PauseView[], holds: AccountHoldView[]): number => waiting(paused.filter(ofAccount)).length + waiting(holds).length;

/** Accounts the rep has paused or held as Not a fit, until Annie has reviewed them: last on the page and not counted in the section bar. Once she approves, they leave the feed (a send back puts the campaign back with the rep). */
export function FitmentReview({ paused, holds, onChanged }: { paused: PauseView[]; holds: AccountHoldView[]; onChanged: () => void }) {
  const pausedHere = waiting(paused.filter(ofAccount));
  const heldHere = waiting(holds);
  if (!pausedHere.length && !heldHere.length) return null;
  return (
    <section aria-label="Waiting for Fitment Review" className="flex flex-col gap-3 border-t border-line pt-4" data-tour="review-fitment">
      <div>
        <h2 className="text-sm font-semibold text-fg">Waiting for Fitment Review</h2>
        <p className="text-xs text-fg-muted">You have paused or held these. Annie reviews them, and they leave this page once she approves, or come back to you if she sends them back. Nothing for you to do.</p>
      </div>
      <PausedCampaigns paused={pausedHere} onChanged={onChanged} />
      <AccountHolds holds={heldHere} onChanged={onChanged} />
    </section>
  );
}
