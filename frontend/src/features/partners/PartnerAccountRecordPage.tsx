import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Handshake } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { getGetPartnerAccountQueryKey, useChangePartnerAccount, useGetPartnerAccount, usePartnerTeam } from "@/shared/api/generated/partner-accounts/partner-accounts";
import type { PartnerAccountChange, PartnerAccountRecord } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatMoney } from "@/shared/lib/format";
import { Button, Card, CardHeader, EmptyState, ErrorState, IconMark, KeyValue, MultiSelect, Page, PageHeader, Select, Skeleton, toast } from "@/shared/ui";
import { TagsRow } from "@/features/tags/TagsRow";
import { PartnerPeople } from "./PartnerPeople";
import { PartnerSalesDeals } from "./PartnerSalesDeals";
import { PartnerStatus } from "./PartnerStatus";
import { TAG_LABELS, usePartnerTags } from "./usePartnerTags";

/** A partner account (spec 46.4): its partner owners and tags, its deals, and whether Sales works it too. */
export function PartnerAccountRecordPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const record = useGetPartnerAccount(id);
  const { data: team } = usePartnerTeam();
  const options = usePartnerTags();
  const change = useChangePartnerAccount();
  const saved = (next: PartnerAccountRecord) => queryClient.setQueryData(getGetPartnerAccountQueryKey(id), next);
  const save = (data: PartnerAccountChange) =>
    change.mutate({ companyId: id, data }, { onSuccess: saved, onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't save that") });

  if (record.isLoading) return <Page><Skeleton className="h-40" /></Page>; // prettier-ignore
  if (record.error || !record.data) return <Page><ErrorState title="This partner account didn't load" action={<Button size="sm" onClick={() => void record.refetch()}>Try again</Button>} /></Page>; // prettier-ignore
  const account = record.data;
  const owner = (slot: "ae" | "sdr") => (
    <Select
      aria-label={slot === "ae" ? "Partner AE" : "Partner SDR"}
      value={account[slot]?.id ?? ""}
      onChange={(event) => save(event.target.value ? { [`${slot}_id`]: event.target.value } : { [`clear_${slot}`]: true })}
    >
      <option value="">{slot === "ae" ? "No owner" : "No SDR"}</option>
      {(team ?? []).map((person) => (
        <option key={person.id} value={person.id}>
          {person.name}
        </option>
      ))}
    </Select>
  );
  const single = (field: "tier" | "motion" | "source") => (
    <Select aria-label={TAG_LABELS[field]} value={account[field] ?? ""} onChange={(event) => save({ [field]: event.target.value })}>
      <option value="">Not set</option>
      {options[field].map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </Select>
  );

  return (
    <Page>
      <PageHeader
        eyebrow={
          <Link to="/partners/accounts" className="inline-flex items-center gap-1 hover:text-fg">
            <ArrowLeft className="size-3" /> Partner accounts
          </Link>
        }
        title={account.name}
        meta={account.domain ?? undefined}
        icon={
          <IconMark>
            <Handshake className="size-4" />
          </IconMark>
        }
        description={
          account.also_sales ? (
            <span data-tour="partner-also-sales">
              Also a sales account: AE {account.also_sales.ae ?? "none"}
              {account.also_sales.deal_stage ? `, deal ${account.also_sales.deal_stage}` : ""}
            </span>
          ) : undefined
        }
      />
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        <Card data-tour="partner-owners">
          <CardHeader title="Partner owners" />
          <div className="flex flex-col gap-3 p-4">
            <KeyValue label="Partner AE">{owner("ae")}</KeyValue>
            <KeyValue label="Partner SDR">{owner("sdr")}</KeyValue>
            <p className="text-xs text-fg-muted">Its live partner deals take the same AE and SDR. Sales keeps its own owners.</p>
          </div>
        </Card>
        <Card data-tour="partner-tags">
          <CardHeader title="Tags" />
          <div className="flex flex-col gap-3 p-4">
            <KeyValue label="My tags"><TagsRow accountId={account.id} /></KeyValue>
            <KeyValue label={TAG_LABELS.partner_type}>
              <MultiSelect label={TAG_LABELS.partner_type} options={options.partner_type} value={account.partner_types} onChange={(partner_types) => save({ partner_types })} />
            </KeyValue>
            <KeyValue label={TAG_LABELS.platforms}>
              <MultiSelect label={TAG_LABELS.platforms} options={options.platforms} value={account.platforms} onChange={(platforms) => save({ platforms })} />
            </KeyValue>
            <KeyValue label={TAG_LABELS.tier}>{single("tier")}</KeyValue>
            <KeyValue label={TAG_LABELS.motion}>{single("motion")}</KeyValue>
            <KeyValue label={TAG_LABELS.source}>{single("source")}</KeyValue>
          </div>
        </Card>
        <Card>
          <CardHeader title="Partner deals" />
          <div className="flex flex-col gap-2 p-4">
            {account.deals.length ? (
              account.deals.map((deal) => (
                <Link key={deal.id} to={`/partners/deals/${deal.id}`} className="flex items-center justify-between gap-2 text-sm hover:text-accent">
                  <span className="truncate">{deal.name}</span>
                  <span className="shrink-0 text-fg-muted">
                    {deal.stage_label}
                    {deal.value != null ? ` · ${formatMoney(deal.value)}` : ""}
                  </span>
                </Link>
              ))
            ) : (
              <EmptyState title="No partner deals yet" />
            )}
          </div>
        </Card>
        <PartnerSalesDeals account={account} onSaved={saved} />
        <PartnerStatus account={account} />
        <PartnerPeople companyId={account.id} />
      </div>
    </Page>
  );
}

export default PartnerAccountRecordPage;
