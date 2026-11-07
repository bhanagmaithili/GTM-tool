import { useMutation } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { AccountPicker, type PickedAccount } from "@/features/accounts/AccountPicker";
import { useGetAccount } from "@/shared/api/generated/accounts/accounts";
import type { DealOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { createDeal, type DuplicateDeal, type NewDeal } from "@/shared/api/legacy";
import { tidyChannel } from "@/shared/lib/channels";
import { formatDate } from "@/shared/lib/format";
import { usePageWorkspace } from "@/shared/session/workspace";
import { Button, Dialog, toast } from "@/shared/ui";
import { emptyDealForm, missingFields, type DealForm } from "./dealForm";
import { DealFormFields } from "./DealFormFields";
import { useRefreshDeals } from "./useRefreshDeals";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  stage?: string;
  account?: PickedAccount;
  /** Fields to start from, e.g. a converted prospect's name and owners. */
  initial?: Partial<DealForm>;
  /** After the deal exists: e.g. link the prospect it came from. Replaces the default toast. */
  onCreated?: (dealId: string, name: string) => void;
}

/** A new deal with what the team needs from day one: owners, the meeting that created it, and where it came from. */
export function NewDealDialog({ open, onOpenChange, options, team, me, stage, account, initial, onCreated }: Props) {
  const navigate = useNavigate();
  const refresh = useRefreshDeals();
  const [form, setForm] = useState<DealForm>(() => ({ ...emptyDealForm(me, stage, account), ...initial }));
  const [tried, setTried] = useState(false);
  const [duplicate, setDuplicate] = useState<DuplicateDeal | null>(null);

  useEffect(() => {
    if (open) {
      setForm({ ...emptyDealForm(me, stage ?? options?.stages.find((s) => s.group === "active")?.id, account), ...initial });
      setTried(false);
      setDuplicate(null);
    }
  }, [account, initial, me, open, options, stage]);

  // An empty AE or SDR takes the account's, and moves on if the account changes before anyone's picked someone else.
  const accountId = form.account?.id ?? "";
  const partner = usePageWorkspace() === "partner";
  const picked = useGetAccount(accountId, { query: { enabled: open && Boolean(accountId) && !partner } });
  const copied = useRef({ ae: "", sdr: "" });
  // A partner deal starts with the account's partner AE and SDR, never its Sales owners (and none if it has no partner owner).
  const owner = partner ? (form.account ? (form.account.partner_ae_id ?? "") : null) : picked.data?.id === accountId ? (picked.data.owner?.id ?? "") : null;
  const sdr = partner ? (form.account ? (form.account.partner_sdr_id ?? "") : null) : picked.data?.id === accountId ? (picked.data.sdr?.id ?? "") : null;
  useEffect(() => {
    if (owner === null || sdr === null) return;
    const onTeam = (id: string) => (team?.some((member) => member.id === id) ? id : "");
    const next = { ae: onTeam(owner), sdr: onTeam(sdr) };
    setForm((current) => ({
      ...current,
      ae: !current.ae || current.ae === copied.current.ae ? (partner ? next.ae : next.ae || current.ae) : current.ae,
      sdr: !current.sdr || current.sdr === copied.current.sdr ? (partner ? next.sdr : next.sdr || current.sdr) : current.sdr,
    }));
    copied.current = next;
  }, [owner, sdr, team, partner]);

  const stageLabel = options?.stages.find((s) => s.id === form.stage)?.label ?? "";
  const missing = missingFields(form, stageLabel, options?.marketing_sources, partner);

  const create = useMutation({
    mutationFn: (confirmDuplicate: boolean) => {
      const deal: NewDeal = {
        name: form.name.trim(),
        company_id: form.account?.id ?? "",
        stage: form.stage || undefined,
        priority_tag: form.priority || null,
        assigned_to_id: form.ae || null,
        sdr_id: form.sdr || null,
        geography: form.geography || null,
        value: form.value ? Number(form.value) : null,
        currency_code: form.currency,
        close_date_est: form.meetingDate || null,
        meeting_booked_with: form.meetingWith || null,
        meeting_booked_from: form.meetingFrom || null,
        source: form.source || null,
        is_marketing_lead: form.marketing,
        marketing_source: form.marketing ? tidyChannel(form.marketingSource) : null,
        confirm_duplicate: confirmDuplicate,
      };
      return createDeal(deal);
    },
    onSuccess: (created) => {
      refresh();
      onOpenChange(false);
      if (onCreated) onCreated(created.id, form.name.trim());
      else toast.success(`${form.name.trim()} created`, { action: { label: "Open", onClick: () => navigate(`/deals/${created.id}`) } });
    },
    onError: (error) => {
      const existing = isApiError(error) && error.status === 409 ? (error.body as { existing_deal?: DuplicateDeal } | undefined)?.existing_deal : undefined;
      if (existing) setDuplicate(existing);
      else toast.error(isApiError(error) ? error.message : "Couldn't create the deal");
    },
  });

  const submit = () => {
    setTried(true);
    if (missing.length === 0) create.mutate(false);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !create.isPending && onOpenChange(next)}
      title="New deal"
      className="w-[min(40rem,calc(100vw-2rem))]"
      footer={
        <>
          {tried && missing.length ? <span className="min-w-0 flex-1 self-center text-xs text-danger">Complete: {missing.join(", ")}</span> : null}
          <Button onClick={() => onOpenChange(false)} disabled={create.isPending}>
            Cancel
          </Button>
          <Button variant="primary" loading={create.isPending} onClick={submit}>
            Create deal
          </Button>
        </>
      }
    >
      {duplicate ? (
        <div role="alert" className="mb-4 flex flex-col gap-2 rounded-lg border border-warning bg-warning-soft p-3 text-sm text-fg">
          <span className="flex items-center gap-2 font-medium">
            <AlertTriangle aria-hidden className="size-4 text-warning" /> {form.account?.name} already has a live deal named “{duplicate.name}”
          </span>
          <span className="text-fg-muted">
            In {options?.stages.find((s) => s.id === duplicate.stage)?.label ?? duplicate.stage}
            {duplicate.created_at ? `, created ${formatDate(duplicate.created_at)}` : ""}.
          </span>
          <span className="flex gap-2">
            <Button size="sm" onClick={() => navigate(`/deals/${duplicate.id}`)}>
              Open existing deal
            </Button>
            <Button size="sm" variant="ghost" loading={create.isPending} onClick={() => create.mutate(true)}>
              Create anyway
            </Button>
          </span>
        </div>
      ) : null}
      <DealFormFields form={form} setForm={setForm} options={options} team={team} tried={tried} stageLabel={stageLabel} partner={partner} accountPicker={<AccountPicker partner={partner} value={form.account} onChange={(picked) => setForm({ ...form, account: picked, name: form.name || `${picked.name} – ${partner ? "Partnership" : "Beacon"}` })} invalid={tried && !form.account} />} />
    </Dialog>
  );
}
