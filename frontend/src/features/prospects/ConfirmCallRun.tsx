import type { ProspectListItem } from "@/shared/api/generated/model";
import { CALL_CAP } from "@/features/calls/useCallBlock";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog } from "@/shared/ui";

const plural = (count: number, one: string, many: string) => `${formatNumber(count)} ${count === 1 ? one : many}`;

/** A run past one page asks first: "Call 214 people at 6 accounts?", and says so when the list is bigger than one run takes (the first 300, those in their calling hours first). */
export function ConfirmCallRun({ run, onCancel, onStart }: { run: { rows: ProspectListItem[]; total: number }; onCancel: () => void; onStart: () => void }) {
  const accounts = new Set(run.rows.map((row) => row.account?.id ?? row.id)).size;
  const capped = run.total > CALL_CAP;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onCancel()}
      title={`Call ${plural(run.rows.length, "person", "people")} at ${plural(accounts, "account", "accounts")}?`}
      description={capped ? `${formatNumber(run.total)} can be called. A run takes ${CALL_CAP}, so this calls the first ${CALL_CAP}, those in their calling hours first. The rest stay on the list for the next run.` : "They're called one after another, those in their calling hours first. Save & call next moves on to the next."}
      footer={
        <>
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
          <Button variant="primary" onClick={onStart}>
            Start calling
          </Button>
        </>
      }
    >
      {null}
    </Dialog>
  );
}
