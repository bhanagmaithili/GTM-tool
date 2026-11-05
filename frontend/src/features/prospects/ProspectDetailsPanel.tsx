import { useQueryClient } from "@tanstack/react-query";
import { Check, ChevronRight, Pencil } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useChannelLabel } from "@/features/marketing/useChannels";
import type { ProspectDetail, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { getGetProspectQueryKey } from "@/shared/api/generated/prospects/prospects";
import { formatDate, humanize } from "@/shared/lib/format";
import { usePreference } from "@/shared/session/preferences";
import { Button, InlineEdit, SourceNote, Tag, Tooltip } from "@/shared/ui";
import { emailState, historyOutcomeLabel, prospectStateLabel } from "./agentFields";
import { EmailCheckBox } from "./EmailCheckBox";
import { FindEmail } from "./FindEmail";
import { LocalTime, OptionTag, ProspectOwnerCell } from "./ProspectCells";
import { PhonesDialog } from "./PhonesDialog";
import { LinkedInSent } from "./LinkedInSent";
import { useReach } from "@/features/reach/reach";
import { safeLinkedIn } from "./links";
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
  /** Phone, email and LinkedIn: any rep, not only the prospect's own. */
  canEditContact?: boolean;
  canAssign: boolean;
  now: Date;
  save: SaveProspect;
}

/** Owners, how to reach them (editable in place, with sources), what prospecting found, past outreach and profile. */
export function ProspectDetailsPanel({ prospect: p, options, team, canEdit, canEditContact = canEdit, canAssign, now, save }: Props) {
  const queryClient = useQueryClient();
  const [editingPhones, setEditingPhones] = useState(false);
  const [more, setMore] = usePreference<boolean>("prospect.more_details", false);
  const reach = useReach();
  const linkedin = safeLinkedIn(p.linkedin_url);
  const channelName = useChannelLabel(p.lead_origin === "marketing");
  const email = emailState(p);
  const outcome = historyOutcomeLabel(p.history_outcome);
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
            <ProspectOwnerCell prospectId={p.id} role="sdr" person={p.sdr} team={team} canAssign={canAssign} fromAccount={Boolean(p.account)} />
          </div>
        </Row>
        <Row label="AE">
          <div className="py-0.5">
            <ProspectOwnerCell prospectId={p.id} role="ae" person={p.owner} team={team} canAssign={canAssign} fromAccount={Boolean(p.account)} />
          </div>
        </Row>
      </Section>

      <Section title="Contact">
        <Row label="Email">
          <InlineEdit
            label="Email"
            value={p.email}
            readOnly={!canEditContact}
            onSave={(value) => save("email", value)}
          />
          <div className="flex flex-wrap items-center gap-1.5">
            {p.email ? (
              <Tooltip content={email.hint}>
                <span className="shrink-0">
                  {email.sendable ? (
                    <span className="inline-flex items-center gap-1 text-xs text-success">
                      <Check aria-hidden className="size-3" /> {email.label}
                    </span>
                  ) : (
                    <Tag color="red">{email.label}</Tag>
                  )}
                </span>
              </Tooltip>
            ) : null}
            <SourceNote mark={p.provenance.email} />
            {p.email ? null : <FindEmail prospectId={p.id} status={p.email_status} />}
          </div>
          {p.email_check ? <EmailCheckBox contactId={p.id} check={p.email_check} sendable={p.email_sendable} readOnly={!canEdit} onChanged={() => void queryClient.invalidateQueries({ queryKey: getGetProspectQueryKey(p.id) })} /> : null}
        </Row>
        <Row label="Phone">
          <InlineEdit
            label="Phone"
            value={p.phone}
            display={
              p.phone ? (
                <span className="flex min-w-0 items-center gap-1.5">
                  <span className="truncate">{p.phone}</span>
                  {p.phone_type ? <Tag>{humanize(p.phone_type)}</Tag> : null}
                  {p.phone_status === "invalid" ? <Tag color="red">Invalid</Tag> : null}
                </span>
              ) : undefined
            }
            readOnly={!canEditContact}
            onSave={(value) => save("phone", value)}
          />
          <SourceNote mark={p.provenance.phone} />
        </Row>
        <Row label="Other phones">
          <div className="flex min-h-7 flex-col items-start gap-0.5 py-1 text-sm">
            {p.additional_phones.map((phone) => (
              <button key={phone.number} type="button" onClick={() => reach.call({ prospectId: p.id, phone: phone.number, dialOnOpen: true })} className="text-left text-fg hover:underline">
                {phone.number}
                {phone.label ? <span className="text-fg-subtle"> · {humanize(phone.label)}</span> : null}
              </button>
            ))}
            {canEditContact ? (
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
                <a href={linkedin} target="_blank" rel="noreferrer" className="block truncate text-accent hover:underline" onClick={(event) => event.stopPropagation()}>
                  {linkedin.replace(/^https?:\/\/(www\.)?/, "")}
                </a>
              ) : undefined
            }
            readOnly={!canEditContact}
            onSave={(value) => save("linkedin_url", value)}
          />
          <SourceNote mark={p.provenance.linkedin_url} />
        </Row>
        {p.location ? (
          <Row label="Location">
            <Static>{p.location}</Static>
          </Row>
        ) : null}
        <Row label="Time zone">
          <InlineEdit
            kind="select"
            label="Time zone"
            emptyLabel="Not set"
            value={p.timezone}
            options={zoneOptions(p.timezone)}
            display={p.timezone ? <LocalTime timezone={p.timezone} source={p.timezone_source} now={now} /> : undefined}
            readOnly={!canEdit}
            onSave={(value) => save("timezone", value)}
          />
        </Row>
      </Section>

      {p.conflicts.length ? (
        <Section title="To check">
          {p.conflicts.map((conflict, index) => (
            <Row key={`${conflict.field}-${index}`} label={humanize(conflict.field)}>
              <div className="min-h-7 py-1 text-sm break-words text-fg">
                {conflict.value}
                <span className="block text-xs text-fg-subtle">From {conflict.source}. What's on the record stays until someone changes it.</span>
              </div>
            </Row>
          ))}
        </Section>
      ) : null}

      <div className="px-4 py-3 md:px-5">
        <button type="button" aria-expanded={more} onClick={() => setMore(!more)} className="flex items-center gap-1 text-xs font-medium text-fg-muted hover:text-fg">
          <ChevronRight aria-hidden className={more ? "size-3.5 rotate-90" : "size-3.5"} /> More details
        </button>
      </div>
      {more ? (
        <>
      <Section title="Prospecting">
        <Row label="Status">
          <Static>{prospectStateLabel(p.prospect_status)}</Static>
        </Row>
        {p.prospected_at ? (
          <Row label="Last looked at">
            <Static>{formatDate(p.prospected_at)}</Static>
          </Row>
        ) : null}
      </Section>

      {outcome || p.touch_count ? (
        <Section title="Past outreach">
          {outcome ? (
            <Row label="Came to">
              <Static>{outcome}</Static>
            </Row>
          ) : null}
          {p.touch_count ? (
            <Row label="Touches">
              <Static>
                {p.touch_count}
                {p.last_channel ? ` · last by ${humanize(p.last_channel).toLowerCase()}` : ""}
                {p.last_touched_at ? ` on ${formatDate(p.last_touched_at)}` : ""}
              </Static>
            </Row>
          ) : null}
        </Section>
      ) : null}

      <Section title="Profile">
        {text("first_name", "First name")}
        {text("last_name", "Last name")}
        {text("title", "Title")}
        {text("seniority", "Seniority")}
        <Row label="LinkedIn status">
          <Static>{p.linkedin_status ? <OptionTag options={options?.linkedin_statuses} value={p.linkedin_status} /> : null}</Static>
        </Row>
        <LinkedInSent prospectId={p.id} row={(words) => <Row label="Sent on LinkedIn">{words}</Row>} />
        {p.past_companies.length ? (
          <Row label="Past companies">
            <Static>{p.past_companies.join(", ")}</Static>
          </Row>
        ) : null}
        {p.events.length ? (
          <Row label="Events">
            <Static>{p.events.join(", ")}</Static>
          </Row>
        ) : null}
        <Row label="Source">
          <Static>{p.lead_origin === "marketing" ? `Marketing${p.marketing_channel ? ` · ${channelName(p.marketing_channel)}` : ""}` : p.source_detail || "Sales"}</Static>
        </Row>
        <Row label="Added">
          <Static>{formatDate(p.created_at)}</Static>
        </Row>
      </Section>

        </>
      ) : null}

      {canEdit ? (
        <PhonesDialog phones={p.additional_phones} open={editingPhones} onOpenChange={setEditingPhones} onSave={(phones) => save("additional_phones", phones)} />
      ) : null}
    </div>
  );
}
