import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { getGetAccountEngagementQueryKey, getGetAccountSignalsQueryKey, useGetAccountAiOutreach } from "@/shared/api/generated/accounts/accounts";
import { getGetAccountTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";
import { isApiError } from "@/shared/api/http";
import { deleteAccount, launchAccountCampaign, mergeAccounts } from "@/shared/api/legacyAccounts";
import { usePreference } from "@/shared/session/preferences";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { AccountPicker, type PickedAccount } from "./AccountPicker";
import { DraftAiEmailsDialog } from "./DraftAiEmailsDialog";
import { useRefreshAccounts } from "./useRefreshAccounts";

export type AccountDialog = "merge" | "delete" | "draft" | "launch";

interface Props {
  account: { id: string; name: string };
  dialog: AccountDialog;
  onClose: () => void;
  /** Move between drafting and launching. */
  onSwitch: (dialog: AccountDialog) => void;
}

/** Merge, delete, draft AI emails and launch: the account actions that need a word first. */
export function AccountDialogs({ account, dialog, onClose, onSwitch }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const [duplicate, setDuplicate] = useState<PickedAccount | null>(null);
  const [sender, setSender] = usePreference("outreach.sending_account", "");
  const [campaign, setCampaign] = useState(`${account.name} outreach`);
  const readiness = useGetAccountAiOutreach(account.id, { query: { enabled: dialog === "launch" } });
  const ready = readiness.data?.ready;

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
  const launch = useMutation({
    mutationFn: () => launchAccountCampaign(account.id, sender.trim(), campaign.trim()),
    onSuccess: (result) => {
      refresh(account.id);
      toast.success(`Campaign live: ${result.pushed} prospect${result.pushed === 1 ? "" : "s"} added`, {
        description: [result.failed ? `${result.failed} failed` : "", result.skipped_terminal ? `${result.skipped_terminal} skipped (DND, not interested or meeting booked)` : ""].filter(Boolean).join(" · ") || undefined,
      });
      onClose();
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't launch the campaign"),
  });

  if (dialog === "draft") return <DraftAiEmailsDialog account={account} onClose={onClose} onLaunch={() => onSwitch("launch")} />;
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
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Launch an email campaign"
      description="Puts every prospect here with a drafted email sequence into one Instantly campaign, using the first sequence's cadence. Emails start sending; prospects marked DND, not interested or with a meeting booked are skipped."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={launch.isPending} disabled={!sender.includes("@") || ready === 0} onClick={() => launch.mutate()}>
            Launch campaign
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {ready === 0 ? (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-dashed border-line px-3 py-2 text-sm">
            <span className="min-w-0 flex-1 text-fg-muted">Nobody here has a drafted sequence yet.</span>
            <Button size="sm" onClick={() => onSwitch("draft")}>
              Draft AI emails first
            </Button>
          </div>
        ) : ready ? (
          <p className="text-sm text-fg">
            {ready} drafted sequence{ready === 1 ? "" : "s"} will go out.{" "}
            <button type="button" className="text-accent hover:underline" onClick={() => onSwitch("draft")}>
              Draft more
            </button>
          </p>
        ) : null}
        <Field label="Send from" hint="Your sending account in Instantly">
          <Input value={sender} onChange={(event) => setSender(event.target.value)} placeholder="you@beacon.li" inputMode="email" />
        </Field>
        <Field label="Campaign name">
          <Input value={campaign} onChange={(event) => setCampaign(event.target.value)} />
        </Field>
      </div>
    </Dialog>
  );
}
