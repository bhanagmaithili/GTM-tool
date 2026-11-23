import { useState } from "react";

import { canMarkNotAFit, NotAFitDialog } from "@/features/accounts/NotAFitDialog";
import { useMe } from "@/shared/session/me";
import { Select } from "@/shared/ui";

/**
 * A status dropdown in the row whose one change is Not a fit, for the people who may mark it (admins and Annie). It asks for the reason first, then sets the status
 * and rejects the people, exactly as the Accounts list does. It never ends, pauses or stops a campaign: the rep ends campaigns themselves.
 */
export function EventNotAFit({ accountId, name, status }: { accountId: string | null | undefined; name: string; status: string | null | undefined }) {
  const { data: me } = useMe();
  const [asking, setAsking] = useState(false);
  if (!accountId || status === "not_a_fit" || !canMarkNotAFit(me)) return null;
  return (
    <>
      <Select aria-label={`Status for ${name}`} className="mt-1 min-w-[10rem] lg:min-w-0" value="" onChange={(event) => event.target.value === "not_a_fit" && setAsking(true)}>
        <option value="">Change status…</option>
        <option value="not_a_fit">Not a fit</option>
      </Select>
      <NotAFitDialog accountIds={[accountId]} open={asking} onClose={() => setAsking(false)} onDone={() => setAsking(false)} />
    </>
  );
}
