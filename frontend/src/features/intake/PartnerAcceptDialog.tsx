import { useState } from "react";

import { decideInboundLead } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, toast } from "@/shared/ui";
import { leadName } from "./leads";
import { sideLabel, type SidedLead } from "./side";

/**
 * Accepting a partnership lead is one call: the server makes the partner company, its Partnerships row and the partner
 * prospect, with the partner SDR and never a Sales owner. So this dialog never runs the Sales add-a-prospect flow.
 */
export function PartnerAcceptDialog({ lead, onClose, onDone }: { lead: InboundLead; onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const accept = async () => {
    setBusy(true);
    try {
      await decideInboundLead(lead.id, { status: "accepted" });
      toast.success(`Accepted ${leadName(lead)} as a partner lead`);
      onDone();
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  };
  const label = sideLabel(lead as SidedLead);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Accept ${leadName(lead)}?`}
      description={`Creates ${lead.company_name ?? lead.domain ?? "the company"} as a partner in Partnerships${label ? ` (${label})` : ""} and adds the person as a partner prospect, with the partner SDR. It never gets a Sales owner.`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void accept()}>
            Accept
          </Button>
        </>
      }
    >
      <p className="text-sm text-fg-muted">{lead.message ? `“${lead.message}”` : "Nothing else to fill in: the Partnerships row takes the lead's details."}</p>
    </Dialog>
  );
}
