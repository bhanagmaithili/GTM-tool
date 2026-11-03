import { useMutation } from "@tanstack/react-query";

import { getAccount, updateAccount } from "@/shared/api/generated/accounts/accounts";
import { setDealCredit } from "@/shared/api/generated/plan/plan";
import { isApiError } from "@/shared/api/http";
import { moveDeal, updateDeal, uploadStageNoteAudio } from "@/shared/api/legacy";
import { toast } from "@/shared/ui";
import type { StageNoteBody } from "./stageClose";
import { useRefreshDeals } from "./useRefreshDeals";

export interface Move {
  dealId: string;
  dealName: string;
  accountId: string | null;
  to: string;
  toLabel: string;
  reason?: string | null;
  reasonDetail?: string | null;
  doNotTarget?: boolean;
  doNotTargetReason?: string | null;
  revisitDate?: string | null;
  stageNote?: StageNoteBody | null;
  /** A spoken stage note: kept first, so the move can say which recording it is. */
  audio?: Blob | null;
  /** The Head of Sales letting a move through that's short of the stage's MEDDPICC: their approval, or their Move anyway. */
  override?: { requestId?: string; note?: string; moveAnywayReason?: string };
  /** The deal's use cases after the move, when the stage asks for them. */
  useCases?: string[];
  /** The deal's value, when the stage needs one and the deal had none. */
  value?: number;
  /** The first-year ACV (and the value, when the deal had none), when the stage asks for it. */
  credit?: { value: number | null; firstYearAcv: number };
}

/** Add use cases to the account too: one-way and additive, as on the classic page. */
export async function addToAccount(accountId: string, useCases: string[]) {
  const account = await getAccount(accountId);
  const merged = [...new Set([...account.use_case, ...useCases])];
  if (merged.length !== account.use_case.length) await updateAccount(accountId, { version: account.version, use_case: merged });
}

/**
 * Record the first-year ACV first (the AE can't change it once the deal is won,
 * so a refusal stops the move), then move, then save the use cases. A refused
 * move changes nothing else. MEDDPICC is saved before, in the dialog: the move
 * checks it.
 */
export function useMoveDeal() {
  const refresh = useRefreshDeals();
  return useMutation({
    mutationFn: async (move: Move) => {
      if (move.value !== undefined) await updateDeal(move.dealId, { value: move.value });
      if (move.credit) {
        if (move.credit.value !== null) await updateDeal(move.dealId, { value: move.credit.value });
        await setDealCredit(move.dealId, { first_year_acv: move.credit.firstYearAcv });
      }
      const audioId = move.audio && move.stageNote ? (await uploadStageNoteAudio(move.audio)).audio_id : undefined;
      const stageNote = move.stageNote ? { ...move.stageNote, ...(audioId ? { audio_id: audioId } : {}) } : null;
      const override = { meddpiccRequestId: move.override?.requestId, meddpiccNote: move.override?.note, moveAnywayReason: move.override?.moveAnywayReason };
      await moveDeal(move.dealId, move.to, move.reason, move.reasonDetail, { doNotTarget: move.doNotTarget, doNotTargetReason: move.doNotTargetReason, revisitDate: move.revisitDate, stageNote, ...override });
      try {
        if (move.useCases) await updateDeal(move.dealId, { use_case: move.useCases });
        if (move.useCases?.length && move.accountId) await addToAccount(move.accountId, move.useCases).catch(() => undefined);
      } catch {
        toast.warning("Moved, but the use cases didn't save", { description: "Add them from the deal page." });
      }
      return move;
    },
    onSuccess: (move) => {
      toast.success(`${move.dealName} moved to ${move.toLabel}`);
      refresh(move.dealId);
    },
    onError: (error) => {
      toast.error(isApiError(error) ? error.message : "Move failed", { description: "The deal stayed where it was." });
      refresh();
    },
  });
}
