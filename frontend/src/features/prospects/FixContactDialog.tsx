import { useState } from "react";

import type { ProspectListItem } from "@/shared/api/generated/model";
import { fixProspectContacts } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, toast } from "@/shared/ui";

export const FIX_AT_ONCE = 50;
// What the migration's lookups came to, as a guide: 4,314 records over 334 accounts.
const RECORDS_PER_ACCOUNT = 13;

interface Props {
  /** Everyone selected. The first FIX_AT_ONCE go. */
  people: ProspectListItem[];
  onClose: () => void;
  onDone: () => void;
}

/** What a bulk lookup would spend, before it spends it. Phone numbers stay out: there are too few tokens for a batch. */
export function FixContactDialog({ people, onClose, onDone }: Props) {
  const [busy, setBusy] = useState(false);
  const batch = people.slice(0, FIX_AT_ONCE);
  const lookups = batch.filter((p) => !p.do_not_contact && p.account && (!p.email || p.email_status === "bounced" || !p.linkedin_url));
  const accounts = new Set(lookups.map((p) => p.account?.id)).size;
  const start = async () => {
    setBusy(true);
    try {
      toast.success((await fixProspectContacts({ ids: batch.map((p) => p.id) })).detail);
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't start");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={lookups.length ? `Look up ${formatNumber(lookups.length)} ${lookups.length === 1 ? "person" : "people"}?` : "Nothing to look up"}
      description="This finds a missing email or LinkedIn. It changes nothing already on the record, and it leaves phone numbers out."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={busy} disabled={!lookups.length} onClick={() => void start()}>
            Spend the credits
          </Button>
        </>
      }
    >
      <ul className="list-disc space-y-1 pl-5 text-sm text-fg-muted">
        {lookups.length ? (
          <li>
            About {formatNumber(accounts * RECORDS_PER_ACCOUNT)} MoltSets records across {formatNumber(accounts)} {accounts === 1 ? "account" : "accounts"}, going by what the migration's lookups came to.
          </li>
        ) : null}
        {people.length > FIX_AT_ONCE ? <li>{formatNumber(FIX_AT_ONCE)} at a time, so {formatNumber(people.length - FIX_AT_ONCE)} stay for the next batch.</li> : null}
        {batch.length > lookups.length ? <li>{formatNumber(batch.length - lookups.length)} only need a title or an account, which this can't look up.</li> : null}
      </ul>
    </Dialog>
  );
}
