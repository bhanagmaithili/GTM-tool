import { Button, Dialog } from "@/shared/ui";

/** Ending campaigns is the rep's own click, with the count said first. Nothing ends them for the rep. */
export function EndCampaignsDialog({ names, busy, onCancel, onEnd }: { names: string[]; busy: boolean; onCancel: () => void; onEnd: () => void }) {
  const many = names.length > 1;
  return (
    <Dialog
      open
      onOpenChange={(next) => !next && !busy && onCancel()}
      title={many ? `End ${names.length} campaigns?` : `End the campaign on ${names[0]}?`}
      description="They never start, and nothing is sent to them from it. You can enrol them in a campaign again later."
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onCancel}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy} onClick={onEnd}>
            {many ? `End ${names.length} campaigns` : "End campaign"}
          </Button>
        </>
      }
    >
      {many ? (
        <p className="text-sm text-fg-muted">
          {names.slice(0, 5).join(", ")}
          {names.length > 5 ? ` and ${names.length - 5} more` : ""}.
        </p>
      ) : null}
    </Dialog>
  );
}
