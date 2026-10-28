import { useMutation } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { AccountDetail, AccountOptions, AccountPatch, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { tagAccounts } from "@/shared/api/legacyAccounts";
import { formatNumber } from "@/shared/lib/format";
import { Button, InlineEdit, Popover, PopoverContent, PopoverTrigger, SourceNote, Tag, toast } from "@/shared/ui";
import { OwnerCell } from "./AccountCells";
import { AccountDomains } from "./AccountDomains";
import { EnrichmentStatus } from "./EnrichmentStatus";
import { EventPicker } from "./EventPicker";
import { dispositionColor, labelFor, laneColor } from "./labels";
import { useRefreshAccounts } from "./useRefreshAccounts";

type Field = Exclude<keyof AccountPatch, "version">;

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="px-4 py-4 md:px-5">
      <h2 className="mb-2 text-xs font-medium text-fg-muted">{title}</h2>
      <dl className="flex flex-col gap-0.5">{children}</dl>
      {note ? <p className="mt-1.5 text-xs text-fg-muted">{note}</p> : null}
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[7.25rem_minmax(0,1fr)] items-start gap-2">
      <dt className="truncate pt-1.5 text-sm text-fg-muted">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  );
}

interface Props {
  account: AccountDetail;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
  /** Who may set the account's own AE and SDR, and a shared account's marketing pair (access.ts ownerRights). */
  owners: { own: boolean; marketing: boolean };
  canEdit: boolean;
  save: (field: Field, value: AccountPatch[Field]) => Promise<unknown>;
}

/** The events the account was at (or is tagged for), added and removed in place. */
function Events({ account, options, canEdit }: { account: AccountDetail; options: AccountOptions | undefined; canEdit: boolean }) {
  const refresh = useRefreshAccounts();
  const [picking, setPicking] = useState(false);
  const tag = useMutation({
    mutationFn: ({ event, action }: { event: string; action: "add" | "remove" }) => tagAccounts(event, [account.id], action),
    onSuccess: () => refresh(account.id),
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the events"),
  });
  return (
    <div className="flex min-h-7 flex-wrap items-center gap-1 py-1">
      {account.events.map((event) => (
        <Tag key={event} color="purple">
          {event}
          {canEdit ? (
            <button type="button" aria-label={`Remove ${event}`} className="-mr-1 ml-0.5 rounded hover:opacity-70" onClick={() => tag.mutate({ event, action: "remove" })}>
              <X className="size-3" />
            </button>
          ) : null}
        </Tag>
      ))}
      {!account.events.length && !canEdit ? <span className="text-sm text-fg-subtle">—</span> : null}
      {canEdit ? (
        <Popover open={picking} onOpenChange={setPicking}>
          <PopoverTrigger asChild>
            <Button size="sm" variant="ghost" loading={tag.isPending}>
              <Plus /> Event
            </Button>
          </PopoverTrigger>
          <PopoverContent className="w-64">
            <EventPicker
              events={options?.events ?? []}
              exclude={account.events}
              onPick={(event) => {
                setPicking(false);
                tag.mutate({ event, action: "add" });
              }}
            />
          </PopoverContent>
        </Popover>
      ) : null}
    </div>
  );
}

/** Owners, firmographics (editable in place, with sources) and enrichment. */
export function AccountDetailsPanel({ account, options, team, owners, canEdit, save }: Props) {
  const text = (field: Field & keyof AccountDetail, label: string) => (
    <Row label={label}>
      <InlineEdit label={label} value={account[field] as string | null} readOnly={!canEdit} onSave={(value) => save(field, value)} />
      <SourceNote mark={account.provenance[field]} />
    </Row>
  );
  const investors = [account.pe_investors, account.vc_investors, account.strategic_investors].filter(Boolean).join(" · ");

  return (
    <div className="flex flex-col divide-y divide-line">
      <Section title="Domains">
        <Row label="Website">
          <AccountDomains account={account} canEdit={canEdit} />
        </Row>
      </Section>

      <Section title={account.shared ? "Sourcing team" : "Owners"}>
        <Row label="AE">
          <div className="py-0.5">
            <OwnerCell accountId={account.id} role="ae" person={account.owner} team={team} canAssign={owners.own} />
          </div>
        </Row>
        <Row label="SDR">
          <div className="py-0.5">
            <OwnerCell accountId={account.id} role="sdr" person={account.sdr} team={team} canAssign={owners.own} />
          </div>
        </Row>
      </Section>

      {account.shared ? (
        <Section title="Marketing team" note="It's in Marketing Inbound too. The marketing AE and SDR work its marketing prospects; the sourcing team keeps the rest.">
          <Row label="Marketing AE">
            <div className="py-0.5">
              <OwnerCell accountId={account.id} role="ae" person={account.marketing_owner} team={team} canAssign={owners.marketing} marketing />
            </div>
          </Row>
          <Row label="Marketing SDR">
            <div className="py-0.5">
              <OwnerCell accountId={account.id} role="sdr" person={account.marketing_sdr} team={team} canAssign={owners.marketing} marketing />
            </div>
          </Row>
        </Section>
      ) : null}

      <Section title="Details">
        {text("industry", "Industry")}
        {text("vertical", "Vertical")}
        <Row label="Employees">
          <InlineEdit
            label="Employees"
            kind="number"
            value={account.employee_count}
            display={account.employee_count !== null ? formatNumber(account.employee_count) : undefined}
            readOnly={!canEdit}
            onSave={(value) => save("employee_count", value === null ? null : Number(value))}
          />
          <SourceNote mark={account.provenance.employee_count} />
        </Row>
        {text("headquarters", "Headquarters")}
        {text("region", "Region")}
        {text("funding_stage", "Funding")}
        {text("ownership_stage", "Ownership")}
        {text("priority_tag", "Priority")}
        <Row label="Disposition">
          <InlineEdit
            kind="select"
            label="Disposition"
            emptyLabel="Unreviewed"
            value={account.disposition}
            options={options?.dispositions}
            display={account.disposition ? <Tag color={dispositionColor(account.disposition)}>{labelFor(options?.dispositions, account.disposition)}</Tag> : undefined}
            readOnly={!canEdit}
            onSave={(value) => save("disposition", value)}
          />
        </Row>
        <Row label="Outreach lane">
          <InlineEdit
            kind="select"
            label="Outreach lane"
            emptyLabel="Auto"
            value={account.recommended_outreach_lane}
            options={options?.lanes}
            display={
              account.recommended_outreach_lane ? (
                <Tag color={laneColor(account.recommended_outreach_lane)}>{labelFor(options?.lanes, account.recommended_outreach_lane)}</Tag>
              ) : undefined
            }
            readOnly={!canEdit}
            onSave={(value) => save("recommended_outreach_lane", value)}
          />
        </Row>
        <Row label="Tech stack">
          <div className="flex min-h-7 flex-wrap items-center gap-1 py-1">
            {account.tech_stack.length ? account.tech_stack.slice(0, 14).map((tech) => <Tag key={tech}>{tech}</Tag>) : <span className="text-sm text-fg-subtle">—</span>}
          </div>
          <SourceNote mark={account.provenance.tech_stack} />
        </Row>
        <Row label="Investors">
          <p className="py-1.5 text-sm break-words text-fg">{investors || <span className="text-fg-subtle">—</span>}</p>
        </Row>
        <Row label="Use cases">
          <InlineEdit
            label="Use cases"
            emptyLabel="What they'd use Beacon for"
            value={account.use_case.join(", ") || null}
            readOnly={!canEdit}
            onSave={(value) => save("use_case", (value ?? "").split(",").map((item) => item.trim()).filter(Boolean))}
          />
        </Row>
        <Row label="Events">
          <Events account={account} options={options} canEdit={canEdit} />
        </Row>
      </Section>

      <Section title="Enrichment">
        <EnrichmentStatus accountId={account.id} canEdit={canEdit} />
      </Section>
    </div>
  );
}
