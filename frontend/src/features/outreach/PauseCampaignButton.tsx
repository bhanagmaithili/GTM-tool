import { Pause } from "lucide-react";
import { useState, type ComponentProps } from "react";

import { AddProspectDialog } from "@/features/prospects/AddProspectDialog";
import { Button } from "@/shared/ui";
import { PauseCampaignDialog } from "./PauseDialogs";

type Account = ComponentProps<typeof AddProspectDialog>["account"];

/** Someone referred to a colleague opens the new-contact form on the same account, ready to fill in (spec 30.3). */
export function PauseCampaignButton({ enrollmentId, name, account, disabled, onChanged }: { enrollmentId: string; name: string; account?: Account; disabled?: boolean; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [referred, setReferred] = useState(false);
  return (
    <>
      <Button size="sm" variant="ghost" disabled={disabled} data-tour="pause-campaign" onClick={() => setOpen(true)}>
        <Pause aria-hidden className="size-3.5" /> Pause campaign
      </Button>
      {open ? (
        <PauseCampaignDialog
          target={{ enrollmentId, name }}
          onClose={() => setOpen(false)}
          onDone={(reason) => {
            setOpen(false);
            if (reason === "referred_to_someone_else") setReferred(true);
            else onChanged();
          }}
        />
      ) : null}
      {referred ? (
        <AddProspectDialog
          account={account}
          onClose={() => {
            setReferred(false);
            onChanged();
          }}
        />
      ) : null}
    </>
  );
}
