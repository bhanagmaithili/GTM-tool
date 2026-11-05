import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { monthsFromNow } from "@/features/deals/stageClose";
import {
  getGetAccountHistoryQueryKey,
  getGetAccountQueryKey,
  getGetAccountReviewLaterQueryKey,
  getGetAccountSummaryQueryKey,
  getListAccountsQueryKey,
  setAccountReviewLater,
} from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountOptions } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { setAccountStatus } from "@/shared/api/legacy";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { RepNotAFitDialog } from "./RepNotAFitDialog";
import { DECISION_STATUSES, PARKED_STATUSES, REASON_MIN_LENGTH, REASON_REQUIRED_STATUSES, labelFor } from "./labels";

const REVISIT_IN = [3, 6];
const REACH_OUT_LATER = "reach_out_later";
const NOT_A_FIT = "not_a_fit";

interface Props {
  account: Pick<AccountDetail, "id" | "account_status"> & { name?: string | null };
  options: AccountOptions | undefined;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/**
 * A person only decides four statuses; the rest are worked out from deals, meetings and touches.
 * Status changes still run through the legacy endpoint: DND also stops its prospects' sequences and removes them from Instantly.
 * Not a fit is the rep's Not a fit (RepNotAFitDialog): people rejected and steps held, no campaign ended unless they stop it.
 */
export function StatusDialog({ account, options, open, onOpenChange }: Props) {
  const queryClient = useQueryClient();
  const decided = DECISION_STATUSES.has(account.account_status ?? "") ? (account.account_status ?? "") : "";
  const [status, setStatus] = useState(decided);
  const [reason, setReason] = useState("");
  const [revisitOn, setRevisitOn] = useState(() => monthsFromNow(REVISIT_IN[0]));

  useEffect(() => {
    if (open) {
      setStatus(decided);
      setReason("");
      setRevisitOn(monthsFromNow(REVISIT_IN[0]));
    }
  }, [decided, open]);

  const needsReason = REASON_REQUIRED_STATUSES.has(status) && status !== decided;
  const reasonTooShort = needsReason && reason.trim().length < REASON_MIN_LENGTH;
  const asksDate = status === REACH_OUT_LATER && status !== decided;
  const workedOut = decided ? null : labelFor(options?.statuses, account.account_status);

  const save = useMutation({
    mutationFn: async () => {
      await setAccountStatus(account.id, status || null, needsReason ? reason.trim() : null);
      if (!asksDate) return;
      try {
        await setAccountReviewLater(account.id, { on: revisitOn, note: reason.trim() || undefined });
      } catch (error) {
        // The status stands. The date only brings it back round, so say so rather than failing the save.
        toast.error(isApiError(error) ? error.message : "The status saved, but its review date didn't");
      }
    },
    onSuccess: () => {
      const keys = [
        getGetAccountQueryKey(account.id),
        getGetAccountHistoryQueryKey(account.id),
        getGetAccountReviewLaterQueryKey(account.id),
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

  if (open && status === NOT_A_FIT && decided !== NOT_A_FIT) {
    return <RepNotAFitDialog account={{ id: account.id, name: account.name }} onClose={() => onOpenChange(false)} />;
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Change status"
      description={PARKED_STATUSES.has(status) ? "Parking takes the account out of prospecting and stops its prospects' sequences." : undefined}
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" loading={save.isPending} disabled={status === decided || reasonTooShort || (asksDate && !revisitOn)} onClick={() => save.mutate()}>
            Save status
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Status" hint={status ? undefined : `The CRM works it out from deals, meetings and touches.${workedOut ? ` It reads ${workedOut} now.` : ""}`}>
          <Select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">Work it out automatically</option>
            {options?.statuses
              .filter((option) => DECISION_STATUSES.has(option.value))
              .map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
          </Select>
        </Field>
        {asksDate ? (
          <Field label="Review on" hint="It stays out of prospecting and sourcing until then, and Annie gets a task that day.">
            <div className="flex flex-wrap items-center gap-2">
              <Input type="date" aria-label="Review on" value={revisitOn} onChange={(event) => setRevisitOn(event.target.value)} className="w-44" />
              {REVISIT_IN.map((months) => (
                <Button key={months} size="sm" variant={revisitOn === monthsFromNow(months) ? "secondary" : "ghost"} onClick={() => setRevisitOn(monthsFromNow(months))}>
                  {months} months
                </Button>
              ))}
            </div>
          </Field>
        ) : null}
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
