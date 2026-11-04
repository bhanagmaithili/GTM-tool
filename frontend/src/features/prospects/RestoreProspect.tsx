import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { restoreProspects } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Textarea, toast } from "@/shared/ui";

/** An admin takes back a rejection: they go back to Waiting for review, for whoever decides them, with a note on their timeline. */
export function RestoreProspect({ prospectId, name }: { prospectId: string; name?: string | null }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  if (!me || me.impersonated_by || !me.is_admin) return null;
  const restore = async () => {
    setBusy(true);
    try {
      const result = await restoreProspects({ ids: [prospectId], note: note.trim() || null });
      if (result.restored) {
        toast.success(result.waiting_on_verdict?.length ? "Restored. Their account still needs its ICP verdict, so they show in no queue until it has one." : "Restored. They're waiting for review again.");
      } else {
        toast.error(result.skipped?.[0]?.reason ?? "They couldn't be restored.");
      }
      setOpen(false);
      void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/prospects") });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    // Inside the link that opens the prospect: the button shouldn't follow it as well.
    <span
      className="inline-flex shrink-0 items-center"
      onClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
      }}
    >
      <Button size="xs" variant="ghost" onClick={() => setOpen(true)}>
        Restore
      </Button>
      {open ? (
        <Dialog
          open
          onOpenChange={setOpen}
          title={`Restore ${name || "this prospect"}?`}
          description="They go back to Waiting for review, for whoever decides them. The rejection is kept as a note on their timeline."
          footer={
            <>
              <Button onClick={() => setOpen(false)}>Cancel</Button>
              <Button variant="primary" loading={busy} onClick={() => void restore()}>
                Restore
              </Button>
            </>
          }
        >
          <Textarea aria-label="Why they're coming back (optional)" placeholder="Why they're coming back (optional)" maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />
        </Dialog>
      ) : null}
    </span>
  );
}
