import { useMutation } from "@tanstack/react-query";
import { ChevronRight, Plus, X } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { AccountDetail, AccountOptions, AccountPatch, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { tagAccounts } from "@/shared/api/legacyAccounts";
import { formatDate, formatNumber } from "@/shared/lib/format";
import { usePreference } from "@/shared/session/preferences";
import { Button, InlineEdit, Popover, PopoverContent, PopoverTrigger, SourceNote, Tag, Tooltip, toast } from "@/shared/ui";
import { OwnerCell } from "./AccountCells";
import { AccountDomains } from "./AccountDomains";
import { EventPicker } from "./EventPicker";
import { dispositionColor, labelFor } from "./labels";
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

/** Owners, then the company in five lines, with the rest one click down. Every value keeps its source. */
export function AccountDetailsPanel({ account, options, team, owners, canEdit, save }: Props) {
  const [more, setMore] = usePreference("account.more_details", false);
  const text = (field: Field & keyof AccountDetail, label: string) => (
    <Row label={label}>
      <InlineEdit label={label} emptyLabel={canEdit ? "Add" : "—"} value={account[field] as string | null} readOnly={!canEdit} onSave={(value) => save(field, value)} />
      <SourceNote mark={account.provenance[field]} />
    </Row>
  );
  const investors = [account.pe_investors, account.vc_investors, account.strategic_investors].filter(Boolean).join(" · ");
  // A pasted sentence or an unknown value doesn't get to fill the panel.
  const laneLabel = labelFor(options?.lanes, account.recommended_outreach_lane);

  return (
    <div className="flex flex-col divide-y divide-line">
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
        <Row label="Employees">
          <InlineEdit
            label="Employees"
            kind="number"
            emptyLabel={canEdit ? "Add" : "—"}
            value={account.employee_count}
            display={account.employee_count !== null ? formatNumber(account.employee_count) : undefined}
            readOnly={!canEdit}
            onSave={(value) => save("employee_count", value === null ? null : Number(value))}
          />
          <SourceNote mark={account.provenance.employee_count} />
        </Row>
        {text("headquarters", "HQ")}
        {text("region", "Region")}
        {text("funding_stage", "Funding")}
        <button type="button" aria-expanded={more} className="mt-1.5 inline-flex items-center gap-1 self-start text-xs text-fg-muted hover:text-fg" onClick={() => setMore(!more)}>
          <ChevronRight aria-hidden className={more ? "size-3.5 rotate-90" : "size-3.5"} /> More details
        </button>
        {more ? (
          <>
            {text("vertical", "Vertical")}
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
                display={laneLabel ? <span className="block max-w-40 truncate">{laneLabel}</span> : undefined}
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
            <Row label="Old fit score">
              <Tooltip content="From before the agents. It isn't the rule Sourcing 1 uses.">
                <p className="py-1.5 text-sm text-fg-muted">{account.icp_score ? `${account.icp_score}${account.icp_tier ? ` · ${account.icp_tier}` : ""}` : "—"}</p>
              </Tooltip>
            </Row>
            <Row label="Added">
              <p className="py-1.5 text-sm text-fg-muted">
                {formatDate(account.created_at)}
                {account.created_by_name ? ` by ${account.created_by_name}` : ""}
              </p>
            </Row>
          </>
        ) : null}
      </Section>

      <Section title="Domains">
        <Row label="Website">
          <AccountDomains account={account} canEdit={canEdit} />
        </Row>
      </Section>
    </div>
  );
}
