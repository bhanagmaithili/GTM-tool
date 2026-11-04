import { useEffect, useRef, useState } from "react";

import { skipCampaignStepsAtAccounts } from "@/shared/api/generated/outreach/outreach";
import type { AccountsCampaignsResult } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, toast } from "@/shared/ui";

const plural = (count: number, one: string) => `${count} ${one}${count === 1 ? "" : "s"}`;

/** The one-step skip on every running campaign at the picked accounts: it counts first, so the rep sees what it will skip. */
export function SkipStepsDialog({ accountIds, onClose, onDone }: { accountIds: string[]; onClose: () => void; onDone: () => void }) {
  const [preview, setPreview] = useState<AccountsCampaignsResult | null>(null);
  const [busy, setBusy] = useState(false);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    let live = true;
    skipCampaignStepsAtAccounts({ ids: accountIds, dry_run: true })
      .then((result) => live && setPreview(result))
      .catch((error) => {
        toast.error(isApiError(error) ? error.message : "Couldn't count their campaigns");
        close.current();
      });
    return () => {
      live = false;
    };
  }, [accountIds]);
  const submit = async () => {
    setBusy(true);
    try {
      const result = await skipCampaignStepsAtAccounts({ ids: accountIds });
      toast.success(`${plural(result.done, "step")} skipped. Each campaign goes on to its next step.`);
      onDone();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't skip");
    } finally {
      setBusy(false);
    }
  };
  const none = preview !== null && preview.done === 0;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={`Skip the current step at ${plural(accountIds.length, "account")}?`}
      description="Each running campaign skips the step it's on and goes on to its next one. Nothing else changes."
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy} disabled={preview === null || none} onClick={() => void submit()}>
            {preview && !none ? `Skip ${plural(preview.done, "step")}` : "Skip"}
          </Button>
        </>
      }
    >
      <p className="text-sm text-fg-muted">
        {preview === null
          ? "Counting their campaigns…"
          : none
            ? "There's no running campaign step to skip at these accounts."
            : `${plural(preview.done, "campaign")} will skip a step.`}
        {preview && preview.skipped ? ` ${plural(preview.skipped, "campaign")} stay as they are: they aren't yours to change, or the step is already sending.` : ""}
      </p>
    </Dialog>
  );
}
