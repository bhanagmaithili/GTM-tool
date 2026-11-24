import { useState } from "react";

import { decideInboundLead } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Input, toast } from "@/shared/ui";
import { leadName } from "./leads";

const REASONS = ["Not our ICP", "Student or job seeker", "Vendor pitching us", "Competitor", "Spam"];

/** Close a lead as not a fit (stored as rejected; the Not a fit tab shows both) with a reason, so marketing can see what its forms bring in that sales can't use. */
export function RejectLeadDialog({ lead, onClose, onDone }: { lead: InboundLead; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const reject = async () => {
    setBusy(true);
    try {
      await decideInboundLead(lead.id, { status: "rejected", reason: reason.trim() || null });
      toast.success(`Marked ${leadName(lead)} not a fit`);
      onDone();
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Mark ${leadName(lead)} not a fit?`}
      description="It moves to the Not a fit tab, and can be reopened. Say why, so marketing sees what the forms bring in that sales can't use."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="danger" disabled={busy} onClick={() => void reject()}>
            Not a fit
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-1.5">
          {REASONS.map((option) => (
            <Button key={option} size="xs" variant={reason === option ? "primary" : "secondary"} onClick={() => setReason(option)}>
              {option}
            </Button>
          ))}
        </div>
        <Input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Or say why" aria-label="Reason" />
      </div>
    </Dialog>
  );
}
