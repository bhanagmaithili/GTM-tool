import { useState } from "react";

import { ignoreAgencyAccount, revisitAgencyAccount } from "@/shared/api/generated/migration/migration";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { reportError, useRefreshSourcing } from "./useRefreshSourcing";

/** An Agency account with real intent (spec 31.8): send it to the backlog, where it gets its AE, set it aside, or come back to it. */
export function AgencyActions({ id, company, onApprove }: { id: string; company?: string; onApprove: () => void }) {
  const refresh = useRefreshSourcing();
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
  return (
    <span className="flex flex-wrap items-center gap-1" data-row-action onClick={(event) => event.stopPropagation()}>
      <Button size="sm" disabled={busy} onClick={onApprove}>
        Approve
      </Button>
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
