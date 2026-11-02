import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { findProspectEmail } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, toast, Tooltip } from "@/shared/ui";
import { noEmailReason } from "./noEmail";

/** No address: why not, and asking the Contact Fixer for one. It spends credits, so it only starts on a click. */
export function FindEmail({ prospectId, status }: { prospectId: string; status: string | null | undefined }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const [busy, setBusy] = useState(false);
  const canFind = Boolean(me && !me.impersonated_by && (me.is_admin || me.role === "ae" || me.role === "sdr"));
  const find = async () => {
    setBusy(true);
    try {
      const started = await findProspectEmail(prospectId);
      toast.success(started.detail);
      void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/prospects") });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't start");
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="flex min-w-0 items-center gap-1.5" onClick={(event) => event.stopPropagation()}>
      <span className="truncate text-fg-subtle">{noEmailReason(status) ?? "No email"}</span>
      {canFind ? (
        <Tooltip content="Asks the Contact Fixer for this one person. Uses MoltSets credits.">
          <Button size="xs" variant="ghost" loading={busy} onClick={() => void find()}>
            Find email
          </Button>
        </Tooltip>
      ) : null}
    </span>
  );
}
