import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { StopPreview } from "@/shared/api/generated/model";
import { previewStopForAccount, stopForAccount } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, toast } from "@/shared/ui";

const plural = (count: number, one: string) => `${count} ${one}${count === 1 ? "" : "s"}`;

/** The rep's own "Stop for this account": every open campaign there that's theirs to stop, listed before anything ends. */
export function StopForAccountDialog({ account, onClose }: { account: { id: string; name: string }; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [preview, setPreview] = useState<StopPreview | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    previewStopForAccount(account.id)
      .then((found) => live && setPreview(found))
      .catch((error) => toast.error(isApiError(error) ? error.message : "Couldn't list its campaigns"));
    return () => {
      live = false;
    };
  }, [account.id]);
  const ending = preview?.lines.filter((line) => line.yours) ?? [];
  const staying = (preview?.lines.length ?? 0) - ending.length;
  const submit = async () => {
    setBusy(true);
    try {
      const stopped = await stopForAccount(account.id);
      toast.success(`${plural(stopped.done, "campaign")} stopped at ${account.name}`);
      void queryClient.invalidateQueries({ predicate: (query) => /\/api\/v2\/(accounts|outreach|sequences|prospects)/.test(String(query.queryKey[0])) });
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't stop");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={`Stop every campaign at ${account.name}?`}
      description="These campaigns end now: nothing more is sent, and their open steps and tasks go. It can't be undone; you can start a new campaign later."
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="danger" loading={busy} disabled={!ending.length} onClick={() => void submit()}>
            {ending.length ? `Stop ${plural(ending.length, "campaign")}` : "Stop"}
          </Button>
        </>
      }
    >
      {preview === null ? (
        <p className="text-sm text-fg-muted">Listing its campaigns…</p>
      ) : (
        <ul className="flex flex-col gap-1 text-sm">
          {ending.map((line) => (
            <li key={line.enrollment_id}>
              {line.person}: {line.campaign}, step {line.step}
              {line.status === "paused" ? " (paused)" : ""}
            </li>
          ))}
          {!ending.length ? <li className="text-fg-muted">No campaign here is yours to stop.</li> : null}
          {staying ? <li className="text-fg-muted">{plural(staying, "campaign")} stay: they aren't yours to stop.</li> : null}
        </ul>
      )}
    </Dialog>
  );
}
