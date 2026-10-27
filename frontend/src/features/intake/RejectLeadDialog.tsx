import { useState } from "react";

import { decideInboundLead } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Input, toast } from "@/shared/ui";
import { leadName } from "./leads";

const REASONS = ["Not our ICP", "Student or job seeker", "Vendor pitching us", "Competitor", "Spam"];

/** Reject a lead with a reason, so marketing can see what its forms bring in that sales can't use. */
export function RejectLeadDialog({ lead, onClose, onDone }: { lead: InboundLead; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const reject = async () => {
    setBusy(true);
    try {
      await decideInboundLead(lead.id, { status: "rejected", reason: reason.trim() || null });
      toast.success(`Rejected ${leadName(lead)}`);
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
      title={`Reject ${leadName(lead)}?`}
      description="It stays in the inbox under Rejected, and can be brought back."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="danger" disabled={busy} onClick={() => void reject()}>
            Reject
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
