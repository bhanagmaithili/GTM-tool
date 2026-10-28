import { BadgeCheck, Pencil } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useChannelLabel } from "@/features/marketing/useChannels";
import type { ProspectDetail, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { formatDate, humanize } from "@/shared/lib/format";
import { Button, InlineEdit, SourceNote } from "@/shared/ui";
import { LocalTime, OptionTag, ProspectOwnerCell } from "./ProspectCells";
import { ProspectEnrichment } from "./ProspectEnrichment";
import { PhonesDialog } from "./PhonesDialog";
import { safeLinkedIn, telHref } from "./links";
import type { SaveProspect } from "./useProspectPatch";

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

const Static = ({ children }: { children: ReactNode }) => <div className="min-h-7 py-1 text-sm text-fg">{children ?? <span className="text-fg-subtle">—</span>}</div>;

const supported = (Intl as unknown as { supportedValuesOf?: (key: "timeZone") => string[] }).supportedValuesOf;
const ZONES = supported ? supported("timeZone") : [];

function zoneOptions(current: string | null) {
  const zones = current && !ZONES.includes(current) ? [current, ...ZONES] : ZONES;
  return zones.map((zone) => ({ value: zone, label: zone.replace(/_/g, " ") }));
}

interface Props {
  prospect: ProspectDetail;
  options: ProspectOptions | undefined;
  team: TeamMember[] | undefined;
  canEdit: boolean;
  canAssign: boolean;
  now: Date;
  save: SaveProspect;
}

/** Owners, how to reach them (editable in place, with sources), profile and enrichment. */
export function ProspectDetailsPanel({ prospect: p, options, team, canEdit, canAssign, now, save }: Props) {
  const [editingPhones, setEditingPhones] = useState(false);
  const linkedin = safeLinkedIn(p.linkedin_url);
  const channelName = useChannelLabel(p.lead_origin === "marketing");
  const text = (field: "first_name" | "last_name" | "title" | "seniority", label: string) => (
    <Row label={label}>
      <InlineEdit label={label} value={p[field]} readOnly={!canEdit} onSave={(value) => save(field, value)} />
      <SourceNote mark={p.provenance[field]} />
    </Row>
  );

  return (
    <div className="flex flex-col divide-y divide-line">
      <Section title="Owners">
        <Row label="SDR">
          <div className="py-0.5">
            <ProspectOwnerCell prospectId={p.id} role="sdr" person={p.sdr} team={team} canAssign={canAssign} />
          </div>
        </Row>
        <Row label="AE">
          <div className="py-0.5">
            <ProspectOwnerCell prospectId={p.id} role="ae" person={p.owner} team={team} canAssign={canAssign} />
          </div>
        </Row>
      </Section>

      <Section title="Contact">
        <Row label="Email">
          <InlineEdit
            label="Email"
            value={p.email}
            display={
              p.email ? (
                <span className="flex min-w-0 items-center gap-1.5">
                  <span className="truncate">{p.email}</span>
                  {p.email_verified ? <BadgeCheck aria-label="Verified" className="size-3.5 shrink-0 text-success" /> : null}
                </span>
              ) : undefined
            }
            readOnly={!canEdit}
            onSave={(value) => save("email", value)}
          />
          <SourceNote mark={p.provenance.email} />
        </Row>
        <Row label="Phone">
          <InlineEdit label="Phone" value={p.phone} readOnly={!canEdit} onSave={(value) => save("phone", value)} />
          <SourceNote mark={p.provenance.phone} />
        </Row>
        <Row label="Other phones">
          <div className="flex min-h-7 flex-col items-start gap-0.5 py-1 text-sm">
            {p.additional_phones.map((phone) => (
              <a key={phone.number} href={telHref(phone.number)} className="text-fg hover:underline">
                {phone.number}
                {phone.label ? <span className="text-fg-subtle"> · {humanize(phone.label)}</span> : null}
              </a>
            ))}
            {canEdit ? (
              <Button size="xs" variant="ghost" className="-ml-2" onClick={() => setEditingPhones(true)}>
                <Pencil /> {p.additional_phones.length ? "Edit numbers" : "Add a number"}
              </Button>
            ) : p.additional_phones.length ? null : (
              <span className="text-fg-subtle">—</span>
            )}
          </div>
        </Row>
        <Row label="LinkedIn">
          <InlineEdit
            label="LinkedIn URL"
            emptyLabel="Add LinkedIn profile"
            value={p.linkedin_url}
            display={
              linkedin ? (
                <a href={linkedin} target="_blank" rel="noreferrer" className="truncate text-accent hover:underline" onClick={(event) => event.stopPropagation()}>
                  {linkedin.replace(/^https?:\/\/(www\.)?/, "")}
                </a>
              ) : undefined
            }
            readOnly={!canEdit}
            onSave={(value) => save("linkedin_url", value)}
          />
          <SourceNote mark={p.provenance.linkedin_url} />
        </Row>
        <Row label="Time zone">
          <InlineEdit
            kind="select"
            label="Time zone"
            emptyLabel="Not set"
            value={p.timezone}
            options={zoneOptions(p.timezone)}
            display={p.timezone ? <LocalTime timezone={p.timezone} now={now} /> : undefined}
            readOnly={!canEdit}
            onSave={(value) => save("timezone", value)}
          />
        </Row>
      </Section>

      <Section title="Profile">
        {text("first_name", "First name")}
        {text("last_name", "Last name")}
        {text("title", "Title")}
        {text("seniority", "Seniority")}
        <Row label="Persona">
          <Static>{p.persona ? <OptionTag options={options?.personas} value={p.persona} /> : null}</Static>
        </Row>
        <Row label="Sequence">
          <Static>{p.sequence_status ? <OptionTag options={options?.sequence_statuses} value={p.sequence_status} /> : null}</Static>
        </Row>
        <Row label="LinkedIn status">
          <Static>{p.linkedin_status ? <OptionTag options={options?.linkedin_statuses} value={p.linkedin_status} /> : null}</Static>
        </Row>
        <Row label="Outreach lane">
          <Static>{p.outreach_lane ? humanize(p.outreach_lane) : null}</Static>
        </Row>
        <Row label="Source">
          <Static>{p.lead_origin === "marketing" ? `Marketing${p.marketing_channel ? ` · ${channelName(p.marketing_channel)}` : ""}` : "Sales"}</Static>
        </Row>
        <Row label="Added">
          <Static>{formatDate(p.created_at)}</Static>
        </Row>
      </Section>

      <Section title="Enrichment">
        <ProspectEnrichment prospectId={p.id} canEdit={canEdit} />
      </Section>

      {canEdit ? (
        <PhonesDialog phones={p.additional_phones} open={editingPhones} onOpenChange={setEditingPhones} onSave={(phones) => save("additional_phones", phones)} />
      ) : null}
    </div>
  );
}
