import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { EnrollDialog } from "@/features/sequences/EnrollDialog";
import { getGetAccountEngagementQueryKey, getGetAccountSignalsQueryKey } from "@/shared/api/generated/accounts/accounts";
import { getGetAccountTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";
import { isApiError } from "@/shared/api/http";
import { deleteAccount, mergeAccounts } from "@/shared/api/legacyAccounts";
import { Button, Dialog, Field, toast } from "@/shared/ui";
import { AccountPicker, type PickedAccount } from "./AccountPicker";
import { useRefreshAccounts } from "./useRefreshAccounts";

export type AccountDialog = "merge" | "delete" | "sequence";

interface Props {
  account: { id: string; name: string };
  dialog: AccountDialog;
  onClose: () => void;
}

/** Merge, delete, and add everyone to a sequence: the account actions that need a word first. */
export function AccountDialogs({ account, dialog, onClose }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const [duplicate, setDuplicate] = useState<PickedAccount | null>(null);

  const merge = useMutation({
    mutationFn: () => mergeAccounts(account.id, duplicate?.id ?? ""),
    onSuccess: () => {
      refresh(account.id);
      for (const key of [getGetAccountEngagementQueryKey(account.id), getGetAccountSignalsQueryKey(account.id), getGetAccountTimelineQueryKey(account.id)]) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
      toast.success(`${duplicate?.name} merged into ${account.name}`, { description: "Its prospects, deals and history moved here, and its domain is now an alias." });
      onClose();
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't merge those accounts"),
  });
  const remove = useMutation({
    mutationFn: () => deleteAccount(account.id),
    onSuccess: () => {
      refresh();
      toast.success(`${account.name} deleted`, { description: "An admin can restore it from Settings." });
      navigate("/accounts", { replace: true });
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't delete the account"),
  });
  if (dialog === "sequence") return <EnrollDialog account={account} onClose={onClose} onDone={() => refresh(account.id)} />;
  if (dialog === "merge") {
    return (
      <Dialog
        open
        onOpenChange={(open) => !open && onClose()}
        title={`Merge a duplicate into ${account.name}`}
        description="Its prospects, deals, meetings and history move here, its domains become aliases of this account, and the duplicate is removed. This can't be undone from here."
        footer={
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="danger" loading={merge.isPending} disabled={!duplicate || duplicate.id === account.id} onClick={() => merge.mutate()}>
              Merge into {account.name}
            </Button>
          </>
        }
      >
        <Field label="The duplicate account" error={duplicate?.id === account.id ? "Pick a different account" : undefined}>
          <AccountPicker value={duplicate} onChange={setDuplicate} />
        </Field>
      </Dialog>
    );
  }
  if (dialog === "delete") {
    return (
      <Dialog
        open
        onOpenChange={(open) => !open && onClose()}
        title={`Delete ${account.name}?`}
        description="It leaves every list, prospects included. Nothing is destroyed: its history and past numbers stay, and an admin can restore it."
        footer={
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>
              Delete account
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg-muted">If it's a copy of another account, merge it into that one instead, so its prospects and history carry over.</p>
      </Dialog>
    );
  }
  return null;
}
