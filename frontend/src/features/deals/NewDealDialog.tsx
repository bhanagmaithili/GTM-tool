import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { AccountPicker, type PickedAccount } from "@/features/accounts/AccountPicker";
import { useGetAccount } from "@/shared/api/generated/accounts/accounts";
import { useGetPartnerAccount } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { DealOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { createDeal, type DuplicateDeal, type NewDeal, similarDeals } from "@/shared/api/legacy";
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
  const [refused, setRefused] = useState<DuplicateDeal[]>([]);
  const [separate, setSeparate] = useState(false);
  const [label, setLabel] = useState("");

  useEffect(() => {
    if (open) {
      setForm({ ...emptyDealForm(me, stage ?? options?.stages.find((s) => s.group === "active")?.id, account), ...initial });
      setTried(false);
      setRefused([]);
      setSeparate(false);
      setLabel("");
    }
  }, [account, initial, me, open, options, stage]);

  // An empty AE or SDR takes the account's, and moves on if the account changes before anyone's picked someone else.
  const accountId = form.account?.id ?? "";
  const partner = usePageWorkspace() === "partner";
  const picked = useGetAccount(accountId, { query: { enabled: open && Boolean(accountId) && !partner } });
  // A company Sales works too says so, with its Sales deal's stage: a Sales deal is no reason to hold a partner deal back, only something to know.
  const alsoSales = useGetPartnerAccount(accountId, { query: { enabled: open && partner && Boolean(accountId) } }).data?.also_sales;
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

  // One deal per account: the warning shows as soon as the account is picked, and the server refuses a second open deal anyway.
  const open_here = useQuery({ queryKey: ["similar-deals", accountId], queryFn: () => similarDeals(accountId, ""), enabled: open && Boolean(accountId), retry: false });
  const duplicates = refused.length ? refused : (open_here.data ?? []);
  const stageLabel = options?.stages.find((s) => s.id === form.stage)?.label ?? "";
  const missing = missingFields(form, stageLabel, options?.marketing_sources, partner);

  const create = useMutation({
    mutationFn: () => {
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
        separate_label: separate ? label.trim() : undefined,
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
      const existing = isApiError(error) && error.status === 409 ? (error.body as { existing_deals?: DuplicateDeal[] } | undefined)?.existing_deals : undefined;
      if (existing?.length) setRefused(existing);
      if (existing?.length && separate) toast.error(isApiError(error) ? error.message : "That label is already in use at this account");
      else if (!existing?.length) toast.error(isApiError(error) ? error.message : "Couldn't create the deal");
    },
  });

  const submit = () => {
    setTried(true);
    if (missing.length === 0 && (!duplicates.length || (separate && label.trim()))) create.mutate();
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
      {duplicates.length ? (
        <div role="alert" className="mb-4 flex flex-col gap-2 rounded-lg border border-warning bg-warning-soft p-3 text-sm text-fg">
          <span className="flex items-center gap-2 font-medium">
            <AlertTriangle aria-hidden className="size-4 text-warning" /> {form.account?.name} already has an open deal. One deal per account: add to it.
          </span>
          {duplicates.map((deal) => (
            <span key={deal.id} className="text-fg-muted">
              “{deal.name}”, in {options?.stages.find((s) => s.id === deal.stage)?.label ?? deal.stage}
              {deal.created_at ? `, created ${formatDate(deal.created_at)}` : ""}
              {deal.separate_label ? `, separate deal: ${deal.separate_label}` : ""}.
            </span>
          ))}
          <span className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" onClick={() => navigate(`/deals/${duplicates[0].id}`)}>
              Add to the existing deal
            </Button>
            {separate ? null : (
              <Button size="sm" variant="ghost" onClick={() => setSeparate(true)}>
                This is a separate deal
              </Button>
            )}
          </span>
          {separate ? (
            <label className="flex flex-col gap-1">
              <span className="font-medium">What makes it a separate deal? (a few words, such as “Pilot” or “GetPaid”)</span>
              <input
                aria-label="What makes it a separate deal"
                className="rounded-md border border-border bg-surface px-2 py-1.5 text-fg"
                maxLength={40}
                value={label}
                onChange={(event) => setLabel(event.target.value)}
              />
              {tried && !label.trim() ? <span className="text-xs text-danger">Say what is separate about it, or add to the existing deal.</span> : null}
            </label>
          ) : null}
        </div>
      ) : null}
      {partner && alsoSales ? (
        <p className="mb-4 rounded-lg border border-line bg-surface-raised px-3 py-2 text-sm text-fg-muted">
          Also a sales account: AE {alsoSales.ae ?? "none"}
          {alsoSales.deal_stage ? `, deal ${alsoSales.deal_stage}` : ""}. A Sales deal doesn&apos;t count as a deal here.
        </p>
      ) : null}
      <DealFormFields form={form} setForm={setForm} options={options} team={team} tried={tried} stageLabel={stageLabel} partner={partner} accountPicker={<AccountPicker partner={partner} value={form.account} onChange={(picked) => setForm({ ...form, account: picked, name: form.name || `${picked.name} – ${partner ? "Partnership" : "Beacon"}` })} invalid={tried && !form.account} />} />
    </Dialog>
  );
}
