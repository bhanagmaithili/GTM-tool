import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { markAccountsNotAFit } from "@/shared/api/generated/accounts/accounts";
import type { MeRead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";

/** Spec 51.5: admins and Annie (sales sourcing reviewers). */
export function canMarkNotAFit(me: MeRead | undefined): boolean {
  return Boolean(me && !me.impersonated_by && (me.is_admin || me.capabilities.includes("review_sales_sourcing")));
}

interface Props {
  /** Accounts (company ids). Empty with ``count`` set when the rows have no account yet. */
  accountIds: string[];
  /** How many were selected, when it isn't the number of accounts. */
  count?: number;
  open: boolean;
  onClose: () => void;
  onDone: () => void;
  /** Something else to do with the reason as well, for rows that have no account yet (Sales Sourcing's Ignore). */
  also?: (reason: string) => Promise<void>;
}

/** Not a fit: the account is parked with the reason and its prospects are rejected with it. Nothing is deleted; an admin can undo it. */
export function NotAFitDialog({ accountIds, count, open, onClose, onDone, also }: Props) {
  const queryClient = useQueryClient();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const many = count ?? accountIds.length;
  const save = async () => {
    setBusy(true);
    try {
      const cleaned = reason.trim();
      if (accountIds.length) {
        const result = await markAccountsNotAFit({
          ids: accountIds,
          reason: cleaned,
        });
        const people = result.prospects_rejected;
        toast.success(`${formatNumber(result.changed)} marked Not a fit${people ? `, ${formatNumber(people)} prospect${people === 1 ? "" : "s"} rejected` : ""}`);
        if (result.skipped?.length) toast.info(result.skipped.map((item) => `${item.company}: ${item.reason}`).join(" "));
      }
      if (also) await also(cleaned);
      void queryClient.invalidateQueries();
      setReason("");
      onDone();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save. Nothing was changed.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && !busy && onClose()}
      title={many === 1 ? "Mark this account Not a fit?" : `Mark ${formatNumber(many)} accounts Not a fit?`}
      description="Its prospects are rejected with your reason and leave every queue. Nothing is deleted, and an admin can undo it."
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy} disabled={reason.trim().length < 5} onClick={() => void save()}>
            Not a fit
          </Button>
        </>
      }
    >
      <Field label="Why isn't it a fit?">
        <Textarea
          value={reason}
          maxLength={500}
          rows={3}
          placeholder="For example: too big, partner-led, or no implementation team"
          onChange={(event) => setReason(event.target.value)}
        />
      </Field>
    </Dialog>
  );
}
