import { Pause } from "lucide-react";
import { useState, type ComponentProps } from "react";

import { AddProspectDialog } from "@/features/prospects/AddProspectDialog";
import { Button } from "@/shared/ui";
import { PauseCampaignDialog } from "./PauseDialogs";

type Account = ComponentProps<typeof AddProspectDialog>["account"];
const TOURS = { person: { tour: "pause-campaign" }, account: { tour: "pause-account" } } as const;

/** Someone referred to a colleague opens the new-contact form on the same account, ready to fill in (spec 30.3). */
export function PauseCampaignButton({ enrollmentId, name, account, scope = "person", disabled, onChanged }: { enrollmentId: string; name: string; account?: Account; scope?: "person" | "account"; disabled?: boolean; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [referred, setReferred] = useState(false);
  return (
    <>
      <Button size="sm" variant="ghost" disabled={disabled || (scope === "account" && !account)} data-tour={TOURS[scope].tour} onClick={() => setOpen(true)}>
        <Pause aria-hidden className="size-3.5" /> {scope === "account" ? "Pause account" : "Pause campaign"}
      </Button>
      {open ? (
        <PauseCampaignDialog
          target={{ enrollmentId, name, account: account?.id ? { id: account.id, name: account.name ?? "the account" } : null }}
          scope={scope}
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
