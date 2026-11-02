import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { confirmDealName } from "@/shared/api/generated/deals/deals";
import type { DealDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Tag, Tooltip, toast } from "@/shared/ui";

/** The name shows no trace of the account: a mistaken rename, or a deal on the wrong account. Or neither, so someone can say so. */
export function DealNameCheck({ deal, canEdit }: { deal: DealDetail; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const confirm = async () => {
    setBusy(true);
    try {
      await confirmDealName(deal.id);
      void queryClient.invalidateQueries({ predicate: (query) => typeof query.queryKey[0] === "string" && query.queryKey[0].startsWith("/api/v2/deals") });
      toast.success("Marked as right", { description: "It asks again if the name or the account changes." });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Tooltip content="Change the name, or move the deal to the right account in its details.">
        <span>
          <Tag color="amber">Name doesn't match {deal.account?.name ?? "the account"}</Tag>
        </span>
      </Tooltip>
      {canEdit ? (
        <Button size="xs" variant="ghost" loading={busy} onClick={() => void confirm()}>
          This is right
        </Button>
      ) : null}
    </>
  );
}
