import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Segmented, Select, toast } from "@/shared/ui";
import { leadName } from "./leads";
import { DEFAULT_MOTION, motionName, PARTNER_MOTIONS, SALES_MOTIONS, setLeadSide, sideLabel, type SidedLead } from "./side";

/** "Which side?": Sales or Partnership, and the motion that side works. A person can change it until the lead is accepted; every move is in its history. */
export function SideDialog({ lead, onClose, onDone }: { lead: SidedLead; onClose: () => void; onDone: () => void }) {
  const [side, setSide] = useState<"sales" | "partnership">(lead.side === "partnership" ? "partnership" : "sales");
  const [motion, setMotion] = useState(lead.side === side && lead.motion ? lead.motion : DEFAULT_MOTION[side]);
  const [busy, setBusy] = useState(false);
  const choose = (next: "sales" | "partnership") => {
    setSide(next);
    setMotion(lead.side === next && lead.motion ? lead.motion : DEFAULT_MOTION[next]);
  };
  const motions = side === "sales" ? SALES_MOTIONS : PARTNER_MOTIONS;
  const save = async () => {
    setBusy(true);
    try {
      await setLeadSide(lead.id, side, motion);
      toast.success(side === "partnership" ? "Moved to Partnerships" : "Set as a Sales lead");
      onDone();
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  };
  const current = sideLabel(lead);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Which side is ${leadName(lead)}?`}
      description={`${current ? `Now: ${current}. ` : ""}A Sales lead goes through Marketing inbound as before. A Partnership lead goes to the Partnerships team and never gets a Sales owner. You can change this until the lead is accepted.`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void save()}>
            Save
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Side">
          <Segmented
            label="Side"
            options={[
              { value: "sales", label: "Sales" },
              { value: "partnership", label: "Partnership" },
            ]}
            value={side}
            onChange={choose}
          />
        </Field>
        <Field label="Motion">
          <Select aria-label="Motion" value={motion} onChange={(event) => setMotion(event.target.value)}>
            {motions.map((option) => (
              <option key={option} value={option}>
                {motionName(option)}
              </option>
            ))}
          </Select>
        </Field>
      </div>
    </Dialog>
  );
}
