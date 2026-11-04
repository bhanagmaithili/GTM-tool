import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { ProspectReviewDecision } from "@/shared/api/generated/model";
import { reviewProspect } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, toast, Tooltip } from "@/shared/ui";
import { RepNotAFitDialog } from "@/features/accounts/RepNotAFitDialog";

interface Props {
  prospectId: string;
  sdrId?: string | null;
  ownerId?: string | null;
  /** Their name and account, for Not a fit: "this person or the whole account?". */
  name?: string;
  account?: { id: string; name?: string | null } | null;
}

/** "Waiting for review" answered where it's said: whoever decides them, or a reviewer. */
export function ProspectReviewActions({ prospectId, sdrId, ownerId, name, account }: Props) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const [busy, setBusy] = useState<ProspectReviewDecision | null>(null);
  const [replacing, setReplacing] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  if (!me || me.impersonated_by) return null;
  const reviewer = me.is_admin || me.capabilities.includes("review_sales_sourcing") || me.capabilities.includes("review_partner_sourcing");
  // The rows listed for review are already the ones this person decides (spec 51.4); elsewhere it's the AE, else the SDR.
  if (!reviewer && me.id !== (ownerId ?? sdrId)) return null;
  const decide = async (decision: ProspectReviewDecision) => {
    setBusy(decision);
    try {
      toast.success((await reviewProspect(prospectId, { decision })).detail);
      void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/prospects") });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(null);
    }
  };
  return (
    // Inside the link that opens the prospect: the buttons shouldn't follow it as well.
    <span
      className="inline-flex shrink-0 items-center gap-0.5"
      onClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
      }}
    >
      <Button size="xs" loading={busy === "approve"} disabled={Boolean(busy)} onClick={() => void decide("approve")}>
        Approve
      </Button>
      <Button size="xs" variant="ghost" disabled={Boolean(busy)} onClick={() => setRejecting(true)}>
        Not a fit
      </Button>
      {rejecting ? <RepNotAFitDialog person={{ id: prospectId, name: name ?? "This person" }} account={account} onClose={() => setRejecting(false)} /> : null}
      <Tooltip content="Rejects them and looks for someone else at the account. Uses MoltSets credits.">
        <Button size="xs" variant="ghost" loading={busy === "replace"} disabled={Boolean(busy)} onClick={() => setReplacing(true)}>
          Replace
        </Button>
      </Tooltip>
      {replacing ? (
        <Dialog
          open
          onOpenChange={setReplacing}
          title="Look for someone else?"
          description="This rejects them and looks for someone else at the account. It uses MoltSets credits."
          footer={
            <>
              <Button onClick={() => setReplacing(false)}>Cancel</Button>
              <Button
                variant="primary"
                onClick={() => {
                  setReplacing(false);
                  void decide("replace");
                }}
              >
                Replace them
              </Button>
            </>
          }
        >
          {null}
        </Dialog>
      ) : null}
    </span>
  );
}
