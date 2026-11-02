import type { AccountOptions } from "@/shared/api/generated/model";
import { Dialog } from "@/shared/ui";
import { AccountHistory } from "../AccountHistory";

/** Who changed which field, and when. */
export function HistorySheet({ accountId, options, onClose }: { accountId: string; options: AccountOptions | undefined; onClose: () => void }) {
  return (
    <Dialog open side="right" onOpenChange={(open) => !open && onClose()} title="Change history">
      <AccountHistory accountId={accountId} options={options} />
    </Dialog>
  );
}
