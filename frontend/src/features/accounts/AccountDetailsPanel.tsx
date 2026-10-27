import type { ReactNode } from "react";

import type { AccountDetail, AccountOptions, AccountPatch, TeamMember } from "@/shared/api/generated/model";
import { formatDate, formatNumber, humanize } from "@/shared/lib/format";
import { InlineEdit, Tag, Tooltip } from "@/shared/ui";
import { OwnerCell } from "./AccountCells";
import { dispositionColor, labelFor, laneColor } from "./labels";
import { EnrichmentStatus } from "./EnrichmentStatus";

type Field = Exclude<keyof AccountPatch, "version">;

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="px-4 py-4 md:px-5">
      <h2 className="mb-2 text-xs font-medium text-fg-muted">{title}</h2>
      <dl className="flex flex-col gap-0.5">{children}</dl>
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

/** "Apollo · 26 Oct": where an enriched or hand-edited value came from, and when. */
function SourceNote({ account, field }: { account: AccountDetail; field: string }) {
  const mark = account.provenance[field];
  if (!mark) return null;
  const who = mark.source === "manual" ? "Edited by hand" : mark.source === "import" ? "Imported" : `From ${humanize(mark.source)}`;
  const when = mark.at ? formatDate(mark.at) : null;
  const tip = mark.source === "manual" ? "Edited by hand, so enrichment won't overwrite it" : `${who}${when ? ` on ${when}` : ""}. Enrichment refreshes it unless someone edits it by hand.`;
  return (
    <Tooltip content={tip}>
      <span className="text-2xs text-fg-subtle">
        {mark.source === "manual" ? "Manual" : humanize(mark.source)}
        {when ? ` · ${when}` : ""}
      </span>
    </Tooltip>
  );
}

interface Props {
  account: AccountDetail;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
  isAdmin: boolean;
  canEdit: boolean;
  save: (field: Field, value: string | number | null) => Promise<unknown>;
}

/** Owners, firmographics (editable in place, with sources) and enrichment. */
export function AccountDetailsPanel({ account, options, team, isAdmin, canEdit, save }: Props) {
  const text = (field: Field & keyof AccountDetail, label: string) => (
    <Row label={label}>
      <InlineEdit label={label} value={account[field] as string | null} readOnly={!canEdit} onSave={(value) => save(field, value)} />
      <SourceNote account={account} field={field} />
    </Row>
  );
  const investors = [account.pe_investors, account.vc_investors, account.strategic_investors].filter(Boolean).join(" · ");

  return (
    <div className="flex flex-col divide-y divide-line">
      <Section title="Owners">
        <Row label="AE">
          <div className="py-0.5">
            <OwnerCell accountId={account.id} role="ae" person={account.owner} team={team} canAssign={isAdmin} />
          </div>
        </Row>
        <Row label="SDR">
          <div className="py-0.5">
            <OwnerCell accountId={account.id} role="sdr" person={account.sdr} team={team} canAssign={isAdmin} />
          </div>
        </Row>
      </Section>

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
          <SourceNote account={account} field="employee_count" />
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
          <SourceNote account={account} field="tech_stack" />
        </Row>
        <Row label="Investors">
          <p className="py-1.5 text-sm break-words text-fg">{investors || <span className="text-fg-subtle">—</span>}</p>
        </Row>
        <Row label="Domains">
          <p className="py-1.5 text-sm break-words text-fg">{[account.domain, ...account.additional_domains].join(", ")}</p>
        </Row>
      </Section>

      <Section title="Enrichment">
        <EnrichmentStatus accountId={account.id} canEdit={canEdit} />
      </Section>
    </div>
  );
}
