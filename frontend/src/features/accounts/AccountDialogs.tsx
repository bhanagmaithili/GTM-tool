import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { AskForContacts } from "@/features/prospects/AskForContacts";
import { EnrollDialog } from "@/features/sequences/EnrollDialog";
import { getGetAccountEngagementQueryKey, getGetAccountSignalsQueryKey } from "@/shared/api/generated/accounts/accounts";
import { getGetAccountTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";
import { isApiError } from "@/shared/api/http";
import { deleteAccount, mergeAccounts } from "@/shared/api/legacyAccounts";
import { Button, Dialog, Field, toast } from "@/shared/ui";
import { AccountPicker, type PickedAccount } from "./AccountPicker";
import { useRefreshAccounts } from "./useRefreshAccounts";

export type AccountDialog = "merge" | "delete" | "sequence" | "more_contacts";

interface Props {
  account: { id: string; name: string };
  /** The account's AE and SDR, for an admin to allow another Retry prospecting. */
  owners?: { id: string; name: string }[];
  dialog: AccountDialog;
  onClose: () => void;
  /** Said first when adding everyone to a sequence needs a second thought. */
  warn?: string | null;
  customer?: boolean;
}

/** Merge, delete, and add everyone to a sequence: the account actions that need a word first. */
export function AccountDialogs({ account, owners, dialog, onClose, warn, customer }: Props) {
  const [warned, setWarned] = useState(false);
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
  if (dialog === "more_contacts") return <AskForContacts account={account} owners={owners} note={customer ? "This account is a customer, so nothing looks for people here on its own." : undefined} onClose={onClose} />;
  if (dialog === "sequence" && warn && !warned) {
    return (
      <Dialog
        open
        onOpenChange={(open) => !open && onClose()}
        title={`Add everyone at ${account.name} to a sequence?`}
        description={`${warn} People already in a sequence, or on an open deal, are left out.`}
        footer={
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="primary" onClick={() => setWarned(true)}>
              Choose a sequence
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg-muted">Every message it creates is a draft on Review & send, so nothing goes without a rep's approval.</p>
      </Dialog>
    );
  }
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
