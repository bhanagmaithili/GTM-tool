import { useState } from "react";

import type { DealDetail, TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog } from "@/shared/ui";
import type { SaveDeal } from "./useDealPatch";

type Slot = "assigned_to_id" | "sdr_id";

interface Pending {
  slot: Slot;
  id: string;
  name: string;
}

/**
 * A deal and its account have the same AE and SDR (spec 45.5). A new one on a live deal goes on the account too, and so on its other
 * live deals: when there are some, the person is asked first, with Yes as the default.
 */
export function useOwnerSync(deal: DealDetail, team: TeamMember[] | undefined, save: SaveDeal) {
  const [pending, setPending] = useState<Pending | null>(null);
  const others = deal.other_live_deals ?? 0;
  const pick = (slot: Slot, id: string | null): Promise<unknown> => {
    if (!id || !deal.owner_follows_account || others === 0) return save({ [slot]: id });
    setPending({ slot, id, name: team?.find((member) => member.id === id)?.name ?? "They" });
    return Promise.resolve();
  };
  const go = (alsoAccount: boolean) => {
    if (!pending) return;
    setPending(null);
    void save({ [pending.slot]: pending.id, also_account: alsoAccount }).catch(() => undefined);
  };
  const what = pending?.slot === "sdr_id" ? "SDR" : "AE";
  const dialog = pending ? (
    <Dialog
      open
      onOpenChange={(open) => !open && setPending(null)}
      title={`Also change the account and its ${others} other live ${others === 1 ? "deal" : "deals"}?`}
      footer={
        <>
          <Button variant="ghost" onClick={() => go(false)}>
            Only this deal
          </Button>
          <Button variant="primary" autoFocus onClick={() => go(true)}>
            Change them all
          </Button>
        </>
      }
    >
      <p className="text-sm text-fg-muted">
        {`${pending.name} becomes the ${what} on ${deal.account?.name ?? "the account"} and all its live deals, so the deal and the account match.`}
      </p>
    </Dialog>
  ) : null;
  return { pick, dialog };
}
