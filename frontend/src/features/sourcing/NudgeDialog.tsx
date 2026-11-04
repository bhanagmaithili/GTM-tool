import type { OlderAccount } from "@/shared/api/generated/model";
import { Button, Dialog } from "@/shared/ui";

/** Annie's Nudge: the account's current AE and SDR are told to look again, with its signal. Owners don't change; one who has left isn't told, and it says so. */
export function NudgeDialog({ account, busy, onClose, onNudge }: { account: OlderAccount; busy: boolean; onClose: () => void; onNudge: () => void }) {
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={`Nudge ${account.company}'s owners?`}
      description="Its current AE and SDR get a notification to look at it again, with its signal. The owners don't change."
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy} onClick={onNudge}>
            Nudge
          </Button>
        </>
      }
    >
      <ul className="flex flex-col gap-1 text-sm">
        {(
          [
            ["AE", account.ae],
            ["SDR", account.sdr],
          ] as const
        ).map(([slot, name]) =>
          name ? (
            <li key={slot}>
              {slot}: {name}
              {name.endsWith("(left)") ? <span className="text-fg-muted"> — not told, as they've left</span> : null}
            </li>
          ) : null,
        )}
      </ul>
    </Dialog>
  );
}
