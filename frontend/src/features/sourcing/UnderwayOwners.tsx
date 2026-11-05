import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { chooseOwnersAfterProspecting } from "@/shared/api/generated/migration/migration";
import type { BacklogRow } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Button, Dialog, toast } from "@/shared/ui";
import { OwnerFields, type OwnerChoice } from "./OwnerFields";
import { reportError } from "./useRefreshSourcing";

/**
 * An older account Annie approved, while its prospecting runs: the AE and SDR it goes to when that finishes, picked here.
 * Nothing moves until then, and they're told "A new account has been assigned to you".
 */
export function UnderwayOwners({ row }: { row: BacklogRow }) {
  const underway = row.prospecting_underway;
  const queryClient = useQueryClient();
  const team = useListTeamMembers().data;
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState<OwnerChoice>({ ae: "", sdr: "" });
  const [busy, setBusy] = useState(false);
  if (!underway) return null;
  const picked = [underway.chosen_ae ? `AE ${underway.chosen_ae.name}` : null, underway.chosen_sdr ? `SDR ${underway.chosen_sdr.name}` : null].filter(Boolean).join(", ");
  const start = () => {
    setChoice({ ae: underway.chosen_ae?.id ?? underway.suggested_ae?.id ?? "", sdr: underway.chosen_sdr?.id ?? underway.suggested_sdr?.id ?? "" });
    setOpen(true);
  };
  const save = async () => {
    setBusy(true);
    try {
      await chooseOwnersAfterProspecting(row.id, { ae_id: choice.ae || null, sdr_id: choice.sdr || null });
      toast.success(`${row.company_name} goes to them when its prospecting finishes.`);
      void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/sourcing/backlog") });
      setOpen(false);
    } catch (error) {
      reportError(error, "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="flex flex-col items-start gap-1" onClick={(event) => event.stopPropagation()}>
      <span className="text-xs text-fg-muted">{picked ? `Goes to ${picked}` : underway.suggested_ae ? `Suggested: ${underway.suggested_ae.name}` : "Nobody picked yet"}</span>
      <Button size="xs" onClick={start}>
        Assign AE / SDR
      </Button>
      {open ? (
        <Dialog
          open
          onOpenChange={(next) => !next && !busy && setOpen(false)}
          title={`Who gets ${row.company_name}?`}
          description="Its prospecting is underway. When it finishes, the account and all its prospects go to them, and they're told a new account has been assigned to them."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button variant="primary" loading={busy} disabled={!choice.ae && !choice.sdr} onClick={() => void save()}>
                Save
              </Button>
            </>
          }
        >
          <OwnerFields team={team} value={choice} onChange={setChoice} suggestedAe={underway.suggested_ae} suggestedSdr={underway.suggested_sdr} />
        </Dialog>
      ) : null}
    </span>
  );
}
