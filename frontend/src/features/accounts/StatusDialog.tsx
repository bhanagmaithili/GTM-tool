import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import {
  getGetAccountHistoryQueryKey,
  getGetAccountQueryKey,
  getGetAccountSummaryQueryKey,
  getListAccountsQueryKey,
} from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountOptions } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { setAccountStatus } from "@/shared/api/legacy";
import { Button, Dialog, Field, Select, Textarea, toast } from "@/shared/ui";
import { PARKED_STATUSES, REASON_MIN_LENGTH, REASON_REQUIRED_STATUSES } from "./labels";

interface Props {
  account: Pick<AccountDetail, "id" | "account_status">;
  options: AccountOptions | undefined;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/**
 * Status changes still run through the legacy endpoint: parking an account
 * also stops its prospects' sequences and removes them from Instantly.
 */
export function StatusDialog({ account, options, open, onOpenChange }: Props) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState(account.account_status ?? "");
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (open) {
      setStatus(account.account_status ?? "");
      setReason("");
    }
  }, [account.account_status, open]);

  const needsReason = REASON_REQUIRED_STATUSES.has(status) && status !== account.account_status;
  const reasonTooShort = needsReason && reason.trim().length < REASON_MIN_LENGTH;

  const save = useMutation({
    mutationFn: () => setAccountStatus(account.id, status || null, needsReason ? reason.trim() : null),
    onSuccess: () => {
      const keys = [
        getGetAccountQueryKey(account.id),
        getGetAccountHistoryQueryKey(account.id),
        getListAccountsQueryKey(),
        getGetAccountSummaryQueryKey(),
      ];
      for (const key of keys) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
      toast.success(PARKED_STATUSES.has(status) ? "Account parked; its prospects' outreach was stopped" : "Status updated");
      onOpenChange(false);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the status"),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Change status"
      description={PARKED_STATUSES.has(status) ? "Parking takes the account out of prospecting and stops its prospects' sequences." : undefined}
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button
            variant="primary"
            loading={save.isPending}
            disabled={status === (account.account_status ?? "") || reasonTooShort}
            onClick={() => save.mutate()}
          >
            Save status
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Status">
          <Select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">No status</option>
            {options?.statuses.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Field>
        {needsReason ? (
          <Field
            label="Reason"
            hint={`Required for this status (at least ${REASON_MIN_LENGTH} characters). It's saved in the account's history.`}
            error={reason && reasonTooShort ? "A bit more detail, please" : undefined}
          >
            <Textarea value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
        ) : null}
      </div>
    </Dialog>
  );
}
