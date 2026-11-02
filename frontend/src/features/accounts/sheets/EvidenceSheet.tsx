import { useCheckIntent } from "@/features/intent/useCheckIntent";
import { Button, Dialog } from "@/shared/ui";
import { AccountEvents } from "../AccountEvents";
import { AccountSignals } from "../AccountSignals";
import { AccountSourcing } from "../AccountSourcing";

/** Everything behind "why now", by source, each with its date. Recotap is here as the input it is. */
export function EvidenceSheet({ accountId, canEdit, onClose }: { accountId: string; canEdit: boolean; onClose: () => void }) {
  const checking = useCheckIntent();
  return (
    <Dialog
      open
      side="right"
      onOpenChange={(open) => !open && onClose()}
      title="Evidence"
      description="What the agents found and where it came from."
      footer={
        canEdit ? (
          <Button loading={checking.busy} onClick={() => void checking.check({ account_id: accountId })}>
            Check intent now
          </Button>
        ) : undefined
      }
    >
      <div className="flex flex-col gap-4">
        <AccountSignals accountId={accountId} />
        <AccountSourcing accountId={accountId} />
        <AccountEvents accountId={accountId} />
      </div>
    </Dialog>
  );
}
