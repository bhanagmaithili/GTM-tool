import { linkedinExpectationAcked, linkedinExpectationSent, linkedinExpectationUnreachable, makeLinkedinExpectation } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { toast } from "@/shared/ui";
import { loopAvailable, postExpectation } from "./bridge";

/** Which step each expectation was made for, so a card can tell whether "closed" is about it. */
const made = new Map<string, string>();
export const draftOfExpectation = (expectationId: string): string | undefined => made.get(expectationId);

const IGNORE = () => undefined;

/**
 * The closed loop (12 Nov 2026): the rep is about to do a LinkedIn step by hand, so the CRM makes an expectation, tells the Watchtower in this browser
 * and says so on a toast. Best effort: nothing here ever throws or holds up Open link, Approve and open link or Mark sent. Without Watchtower 0.4.9 or
 * later on the page it does nothing at all.
 */
export async function expectInWatchtower(card: { id: string }): Promise<void> {
  try {
    if (!loopAvailable()) return;
    // A step that has no address, or is already done, is refused: nothing to tell Watchtower and nothing to say.
    const expectation = await makeLinkedinExpectation({ draft_id: card.id }).catch(() => null);
    if (!expectation) return;
    made.set(expectation.id, card.id);
    const answered = postExpectation(expectation);
    void linkedinExpectationSent(expectation.id).catch(IGNORE);
    const ack = await answered;
    if (ack) {
      await linkedinExpectationAcked(expectation.id, { version: ack.version ?? null, queued: ack.queued ?? null }).catch(IGNORE);
      toast.success("Watchtower has it");
    } else {
      await linkedinExpectationUnreachable(expectation.id).catch(IGNORE);
      toast.message("Watchtower isn't running in this browser: it will still check your LinkedIn reads");
    }
  } catch {
    // The loop is best effort.
  }
}
