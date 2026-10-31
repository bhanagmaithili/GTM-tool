import { useState } from "react";

import { assignAgencyAccount, ignoreAgencyAccount, revisitAgencyAccount } from "@/shared/api/generated/migration/migration";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Button, Dialog, Field, Input, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import { reportError, useRefreshSourcing } from "./useRefreshSourcing";

/** An Agency account with real intent (spec 31.8): give it to a rep, set it aside, or come back to it. */
export function AgencyActions({ id, company }: { id: string; company?: string }) {
  const { data: team } = useListTeamMembers({ query: { staleTime: 300_000 } });
  const refresh = useRefreshSourcing();
  const [picking, setPicking] = useState(false);
  const [revisiting, setRevisiting] = useState(false);
  const [on, setOn] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<unknown>, done: string, failed: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      setRevisiting(false);
      refresh();
    } catch (error) {
      reportError(error, failed);
    } finally {
      setBusy(false);
    }
  };
  const assign = (owner: string | null) => {
    setPicking(false);
    if (owner) void run(() => assignAgencyAccount(id, { owner_id: owner }), "Assigned. Prospecting will pick it up.", "Couldn't assign that");
  };
  return (
    <span className="flex flex-wrap items-center gap-1" data-row-action onClick={(event) => event.stopPropagation()}>
      <Popover open={picking} onOpenChange={setPicking}>
        <PopoverTrigger asChild>
          <Button size="sm" variant="primary" disabled={busy}>
            Assign to AE
          </Button>
        </PopoverTrigger>
        <PopoverContent side="top" className="w-60">
          <PersonPicker people={team} preferRole="ae" allowUnassigned={false} onPick={assign} />
        </PopoverContent>
      </Popover>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => ignoreAgencyAccount(id), "Ignored", "Couldn't ignore that")}>
        Ignore
      </Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => setRevisiting(true)}>
        Revisit
      </Button>
      <Dialog
        open={revisiting}
        onOpenChange={setRevisiting}
        title={`Revisit ${company ?? "this account"} on`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRevisiting(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy || !on} onClick={() => void run(() => revisitAgencyAccount(id, { on }), "You'll get a task that day", "Couldn't set that")}>
              Set
            </Button>
          </>
        }
      >
        <Field label="Date">
          <Input type="date" value={on} onChange={(event) => setOn(event.target.value)} />
        </Field>
      </Dialog>
    </span>
  );
}
