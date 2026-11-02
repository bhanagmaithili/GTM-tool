import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetAccountQueryKey, getGetAccountSummaryQueryKey, getListAccountsQueryKey } from "@/shared/api/generated/accounts/accounts";
import type { AccountRef, PicklistOption } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { setAccountStatus, setProspectStatus } from "@/shared/api/legacy";
import { cn } from "@/shared/lib/cn";
import { hasFlag, labelOf } from "@/shared/lib/picklists";
import { Button, Dialog, Field, Tag, Textarea, toast } from "@/shared/ui";
import { useRefreshProspects } from "./useRefreshProspects";

const REASON_MIN_LENGTH = 5;
// What a person decides. Everything else is worked out from deals, meetings and touches, so nobody tags it by hand.
const DECISIONS = new Set(["cold", "not_the_right_prospect", "dnd", "reach_out_later", "not_interested"]);

interface Props {
  prospect: { id: string; name: string; status: string | null; account: AccountRef | null };
  options: PicklistOption[] | undefined;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/**
 * Status changes run through the legacy endpoint, which also links a booked
 * meeting to its deal and keeps disposition history. Statuses the workspace
 * flags "updates_account" (Meeting Booked, Meeting Done) move the account too.
 */
export function ProspectStatusDialog({ prospect, options, open, onOpenChange }: Props) {
  const queryClient = useQueryClient();
  const refresh = useRefreshProspects();
  const decided = DECISIONS.has(prospect.status ?? "") ? (prospect.status ?? "") : "";
  const [status, setStatus] = useState(decided);
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (open) {
      setStatus(decided);
      setReason("");
    }
  }, [decided, open]);

  const changed = status !== decided;
  const needsReason = changed && hasFlag(options, status, "requires_reason");
  const reasonTooShort = needsReason && reason.trim().length < REASON_MIN_LENGTH;
  const movesAccount = changed && Boolean(prospect.account) && hasFlag(options, status, "updates_account");

  const save = useMutation({
    mutationFn: async () => {
      await setProspectStatus(prospect.id, status || null, needsReason ? reason.trim() : null);
      if (movesAccount && prospect.account) await setAccountStatus(prospect.account.id, status);
    },
    onSuccess: () => {
      refresh(prospect.id);
      if (movesAccount && prospect.account) {
        for (const key of [getGetAccountQueryKey(prospect.account.id), getListAccountsQueryKey(), getGetAccountSummaryQueryKey()]) {
          void queryClient.invalidateQueries({ queryKey: key });
        }
      }
      toast.success(movesAccount ? `Status saved; ${prospect.account?.name} moved too` : "Status saved");
      onOpenChange(false);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the status"),
  });

  const choices = [{ value: "", label: "No decision", color: "gray" as const }, ...(options ?? []).filter((option) => DECISIONS.has(option.value))];

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Change status"
      description={`${prospect.name}. The CRM works out the rest from deals, meetings and touches.`}
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" loading={save.isPending} disabled={!changed || reasonTooShort} onClick={() => save.mutate()}>
            Save status
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div role="radiogroup" aria-label="Status" className="grid grid-cols-1 gap-1 sm:grid-cols-2">
          {choices.map((choice) => {
            const checked = choice.value === status;
            return (
              <button
                key={choice.value || "none"}
                type="button"
                role="radio"
                aria-checked={checked}
                onClick={() => setStatus(choice.value)}
                className={cn(
                  "flex h-9 items-center justify-between gap-2 rounded-md border px-2.5 text-left text-sm",
                  checked ? "border-accent bg-accent-soft" : "border-line hover:bg-surface-overlay",
                )}
              >
                <Tag color={choice.color ?? "gray"} dot>
                  {choice.label}
                </Tag>
                {checked ? <Check aria-hidden className="size-4 text-accent" /> : null}
              </button>
            );
          })}
        </div>
        {movesAccount ? (
          <p className="text-sm text-fg-muted">
            {prospect.account?.name} moves to {labelOf(options, status)} as well.
          </p>
        ) : null}
        {needsReason ? (
          <Field
            label="Reason"
            hint={`Required for ${labelOf(options, status)} (at least ${REASON_MIN_LENGTH} characters). It's kept in the prospect's history.`}
            error={reason && reasonTooShort ? "A bit more detail, please" : undefined}
          >
            <Textarea autoFocus value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
        ) : null}
      </div>
    </Dialog>
  );
}
