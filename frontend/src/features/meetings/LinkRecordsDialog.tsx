import { useState } from "react";
import { Link } from "react-router-dom";

import { RecordPicker, type PickedRecord } from "@/features/tasks/RecordPicker";
import type { MeetingDetail } from "@/shared/api/generated/model";
import { Button, Dialog, Field } from "@/shared/ui";
import type { MeetingActions } from "./useMeetingActions";

interface Props {
  meeting: MeetingDetail;
  actions: MeetingActions;
  onClose: () => void;
}

/** The account and deal a meeting belongs to. A link set by hand survives calendar re-syncs. */
export function LinkRecordsDialog({ meeting: m, actions, onClose }: Props) {
  const [account, setAccount] = useState<PickedRecord | null>(m.account ? { type: "company", id: m.account.id, name: m.account.name } : null);
  const [deal, setDeal] = useState<PickedRecord | null>(m.deal ? { type: "deal", id: m.deal.id, name: m.deal.name } : null);
  const [saving, setSaving] = useState(false);
  const save = async (companyId: string | null, dealId: string | null) => {
    setSaving(true);
    const before = { company_id: m.account?.id ?? null, deal_id: m.deal?.id ?? null };
    const ok = await actions.save(m.id, { company_id: companyId, deal_id: dealId, manually_linked: true }, companyId || dealId ? "Links saved" : "Unlinked", before);
    setSaving(false);
    if (ok) onClose();
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Link the account and deal"
      description="The brief, the intel and the credit for this meeting follow these links. Calendar sync leaves a link you set alone."
      footer={
        <>
          {m.account || m.deal ? (
            <Button variant="ghost" className="mr-auto" disabled={saving} onClick={() => void save(null, null)}>
              Unlink both
            </Button>
          ) : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={() => void save(account?.id ?? null, deal?.id ?? null)}>
            Save links
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Account">
          <RecordPicker
            types={["company"]}
            placeholder="Pick the account"
            value={account}
            onChange={(next) => {
              setAccount(next);
              if (next.id !== account?.id) setDeal(null);
            }}
          />
        </Field>
        <Field label="Deal" hint={account ? "Only this account's deals are listed." : undefined}>
          <RecordPicker types={["deal"]} accountId={account?.id} placeholder={account ? "Pick the deal" : "Pick the account first"} value={deal} onChange={setDeal} />
        </Field>
        {account ? null : (
          <p className="text-xs text-fg-muted">
            Company not in the CRM yet?{" "}
            <Link to="/accounts?new=account" className="font-medium text-accent hover:underline">
              Add the account
            </Link>
            , then come back and link it.
          </p>
        )}
      </div>
    </Dialog>
  );
}
