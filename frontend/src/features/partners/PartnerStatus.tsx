import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetPartnerAccountQueryKey, useChangePartnerAccount } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { PartnerAccountRecord } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Card, CardHeader, Dialog, Textarea, toast } from "@/shared/ui";

type Status = "not_a_fit" | "dnd";
const WORDS: Record<Status, string> = { not_a_fit: "Not a fit", dnd: "Do not contact" };
const MIN = 5;

/**
 * A partner account's status (Active, Not a fit, Do not contact). Not a fit and Do not contact stop Partnerships' outreach to the account's people at the
 * moment of sending, and take it off the working lists. Only a person changes it here, with the reason kept on the account.
 */
export function PartnerStatus({ account }: { account: PartnerAccountRecord }) {
  const queryClient = useQueryClient();
  const change = useChangePartnerAccount();
  const [asking, setAsking] = useState<Status | null>(null);
  const [reason, setReason] = useState("");
  const stopped = account.status === "not_a_fit" || account.status === "dnd" ? (account.status as Status) : null;

  const save = (data: { status: string; status_reason?: string }, done?: () => void) =>
    change.mutate(
      { companyId: account.id, data },
      {
        onSuccess: (next) => {
          queryClient.setQueryData(getGetPartnerAccountQueryKey(account.id), next);
          done?.();
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't save that"),
      },
    );
  const open = (status: Status) => {
    setReason("");
    setAsking(status);
  };

  return (
    <Card data-tour="partner-status">
      <CardHeader title="Status" actions={<Badge tone={stopped ? "warning" : "success"}>{stopped ? WORDS[stopped] : account.in_pipeline ? "In pipeline" : "Active"}</Badge>} />
      <div className="flex flex-col gap-3 p-4">
        {stopped ? (
          <>
            <p className="text-sm text-fg">{account.status_reason}</p>
            <p className="text-xs text-fg-muted">Nothing goes to its people from Partnerships, and it's off the working lists. Back to Active lets them go again.</p>
            <Button size="sm" variant="secondary" className="self-start" loading={change.isPending} onClick={() => save({ status: "active" })}>
              Back to Active
            </Button>
          </>
        ) : (
          <>
            <p className="text-xs text-fg-muted">{account.in_pipeline ? "In pipeline: a partner deal is open from the first meeting on, so it reads In pipeline while it is Active. " : "Active. "}Mark it Not a fit or Do not contact to stop Partnerships' outreach to its people and take it off the working lists.</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => open("not_a_fit")}>
                Not a fit
              </Button>
              <Button size="sm" variant="secondary" onClick={() => open("dnd")}>
                Do not contact
              </Button>
            </div>
          </>
        )}
      </div>
      {asking ? (
        <Dialog
          open
          onOpenChange={(next) => !next && !change.isPending && setAsking(null)}
          title={`Mark ${account.name} ${WORDS[asking]}?`}
          description="Nothing goes to its people from Partnerships, and it leaves the working lists. The reason stays with the account, and you can set it back to Active."
          footer={
            <>
              <Button variant="ghost" disabled={change.isPending} onClick={() => setAsking(null)}>
                Cancel
              </Button>
              <Button variant="primary" loading={change.isPending} disabled={reason.trim().length < MIN} onClick={() => save({ status: asking, status_reason: reason.trim() }, () => setAsking(null))}>
                Mark {WORDS[asking]}
              </Button>
            </>
          }
        >
          <Textarea aria-label="Why" placeholder="Why? (at least 5 characters)" value={reason} onChange={(event) => setReason(event.target.value)} rows={3} />
        </Dialog>
      ) : null}
    </Card>
  );
}
