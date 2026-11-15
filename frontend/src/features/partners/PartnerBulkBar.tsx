import { useQueryClient } from "@tanstack/react-query";
import { ListPlus } from "lucide-react";
import { useState } from "react";

import { AccountsEnrollDialog } from "@/features/accounts/AccountsEnrollDialog";
import { getListPartnerAccountsQueryKey, useBulkChangePartnerAccounts } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { PartnerPerson } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Select, Textarea, toast } from "@/shared/ui";

type Stop = "not_a_fit" | "dnd";
const WORDS: Record<Stop, string> = { not_a_fit: "Not a fit", dnd: "Do not contact" };

/** What to do with the partner accounts ticked in the list: give them an owner, add their people to a sequence, or mark them Not a fit or Do not contact (with a reason). */
export function PartnerBulkBar({ ids, team, onClear }: { ids: string[]; team: PartnerPerson[]; onClear: () => void }) {
  const queryClient = useQueryClient();
  const bulk = useBulkChangePartnerAccounts();
  const [stop, setStop] = useState<Stop | null>(null);
  const [reason, setReason] = useState("");
  const [enrolling, setEnrolling] = useState(false);
  if (!ids.length) return null;

  const run = (data: { ae_id?: string; sdr_id?: string; status?: string; status_reason?: string }, done?: () => void) =>
    bulk.mutate(
      { data: { company_ids: ids, ...data } },
      {
        onSuccess: async (result) => {
          await queryClient.invalidateQueries({ queryKey: getListPartnerAccountsQueryKey() });
          const failed = result.failed ?? [];
          toast[failed.length ? "warning" : "success"](`${formatNumber(result.changed)} of ${formatNumber(ids.length)} changed`, { description: failed.length ? `${failed.length} couldn't take it: ${failed[0]}` : undefined });
          onClear();
          done?.();
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change them"),
      },
    );
  const owner = (slot: "ae" | "sdr") => (
    <Select aria-label={slot === "ae" ? "Set partner AE" : "Set partner SDR"} value="" disabled={bulk.isPending} className="h-8 w-40" onChange={(event) => event.target.value && run({ [`${slot}_id`]: event.target.value })}>
      <option value="">{slot === "ae" ? "Set partner AE…" : "Set partner SDR…"}</option>
      {team.map((person) => (
        <option key={person.id} value={person.id}>
          {person.name}
        </option>
      ))}
    </Select>
  );
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface-raised px-4 py-2" data-tour="partner-bulk-bar">
      <span className="text-sm font-medium text-fg">{formatNumber(ids.length)} selected</span>
      {owner("ae")}
      {owner("sdr")}
      <Button size="sm" variant="secondary" disabled={bulk.isPending} onClick={() => setEnrolling(true)}>
        <ListPlus /> Add to sequence
      </Button>
      <Button size="sm" variant="secondary" disabled={bulk.isPending} onClick={() => { setReason(""); setStop("not_a_fit"); }}>
        Not a fit
      </Button>
      <Button size="sm" variant="secondary" disabled={bulk.isPending} onClick={() => { setReason(""); setStop("dnd"); }}>
        Do not contact
      </Button>
      <Button size="sm" variant="ghost" onClick={onClear}>
        Clear
      </Button>
      {enrolling ? (
        <AccountsEnrollDialog
          accountIds={ids}
          onlyFree
          onClose={() => setEnrolling(false)}
          onDone={() => {
            void queryClient.invalidateQueries({ queryKey: getListPartnerAccountsQueryKey() });
            onClear();
          }}
        />
      ) : null}
      {stop ? (
        <Dialog
          open
          onOpenChange={(next) => !next && !bulk.isPending && setStop(null)}
          title={`Mark ${formatNumber(ids.length)} ${ids.length === 1 ? "account" : "accounts"} ${WORDS[stop]}?`}
          description="Nothing goes to their people from Partnerships, and they leave the working lists. The reason stays with each account, and each can be set back to Active."
          footer={
            <>
              <Button variant="ghost" disabled={bulk.isPending} onClick={() => setStop(null)}>
                Cancel
              </Button>
              <Button variant="primary" loading={bulk.isPending} disabled={reason.trim().length < 5} onClick={() => run({ status: stop, status_reason: reason.trim() }, () => setStop(null))}>
                Mark {WORDS[stop]}
              </Button>
            </>
          }
        >
          <Textarea aria-label="Why" placeholder="Why? (at least 5 characters)" value={reason} onChange={(event) => setReason(event.target.value)} rows={3} />
        </Dialog>
      ) : null}
    </div>
  );
}
