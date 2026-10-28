import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { deleteProspect } from "@/shared/api/legacyProspects";
import { toast } from "@/shared/ui";
import { existingDealFor, linkChampion } from "./convert";
import { useRefreshProspects } from "./useRefreshProspects";

/** Converting a prospect to a deal, and deleting one, from their page. */
export function useProspectActions(prospect: ProspectDetail, { onNewDeal, back }: { onNewDeal: () => void; back: string }) {
  const navigate = useNavigate();
  const refresh = useRefreshProspects();
  // A second press while the first delete runs would 404 and report a failure after the success.
  const deleting = useRef(false);
  const [removing, setRemoving] = useState(false);

  const openDeal = async (dealId: string, message: string) => {
    try {
      await linkChampion(dealId, prospect.id);
      toast.success(message);
    } catch {
      toast.warning(`The deal is ready, but linking ${prospect.name} didn't work; add them from the deal`);
    }
    refresh(prospect.id);
    navigate(`/deals/${dealId}`);
  };

  return {
    /** Their deal if the account already has it; otherwise a new one to review. */
    convert: async () => {
      if (!prospect.account) {
        toast.error("Add them to an account first: every deal needs one");
        return;
      }
      try {
        const match = await existingDealFor(prospect);
        if (match) await openDeal(match.id, `${prospect.name} is now the champion on ${match.name}`);
        else onNewDeal();
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "Couldn't check the account's deals");
      }
    },
    created: (dealId: string, dealName: string) => void openDeal(dealId, `${dealName} created with ${prospect.name} as champion`),
    removing,
    remove: async () => {
      if (deleting.current) return;
      deleting.current = true;
      setRemoving(true);
      try {
        await deleteProspect(prospect.id);
        toast.success(`${prospect.name || "The prospect"} deleted`);
        refresh();
        navigate(back);
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "The prospect wasn't deleted");
      } finally {
        deleting.current = false;
        setRemoving(false);
      }
    },
  };
}
