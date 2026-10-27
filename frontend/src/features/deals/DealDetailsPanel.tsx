import { AccountPicker } from "@/features/accounts/AccountPicker";
import type { DealDetail, DealOptions, TeamMember } from "@/shared/api/generated/model";
import { CURRENCIES, money } from "@/shared/lib/money";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { InlineEdit, Select, Tag } from "@/shared/ui";
import { CcAddress, ChoicesField, DateField, OwnerField, Row, Section, TagsField } from "./DealFields";
import { addToAccount } from "./useMoveDeal";
import type { SaveDeal } from "./useDealPatch";

interface Props {
  deal: DealDetail;
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  canEdit: boolean;
  save: SaveDeal;
}

/** Everything about the deal, edited in place; each change saves on its own. */
export function DealDetailsPanel({ deal, options, team, canEdit, save }: Props) {
  const readOnly = !canEdit;
  const pick = (field: "priority_tag" | "health" | "geography" | "source" | "meeting_booked_with" | "meeting_booked_from", label: string, list: { value: string; label: string }[] | undefined, value: string | null, empty = "Not set") => (
    <Row label={label}>
      <InlineEdit kind="select" label={label} emptyLabel={empty} value={value} options={list} display={value ? labelOf(list, value) : undefined} readOnly={readOnly} onSave={(next) => save({ [field]: next })} />
    </Row>
  );
  const [base, detail] = (deal.marketing_source ?? "").includes(":") ? (deal.marketing_source ?? "").split(/:(.*)/s) : [deal.marketing_source ?? "", ""];

  return (
    <div className="flex flex-col divide-y divide-line">
      <Section title="Account and owners">
        <Row label="Account">
          {readOnly ? (
            <p className="py-1.5 text-sm text-fg">{deal.account?.name ?? "—"}</p>
          ) : (
            <div className="py-0.5">
              <AccountPicker value={deal.account} onChange={(account) => void save({ company_id: account.id }).catch(() => undefined)} invalid={!deal.account} />
            </div>
          )}
        </Row>
        <Row label="AE">
          <OwnerField label="AE" role="ae" person={deal.owner} team={team} readOnly={readOnly} onPick={(id) => save({ assigned_to_id: id })} />
        </Row>
        <Row label="SDR">
          <OwnerField label="SDR" role="sdr" person={deal.sdr} team={team} readOnly={readOnly} onPick={(id) => save({ sdr_id: id })} />
        </Row>
      </Section>

      <Section title="Money and dates">
        <Row label="Value">
          <div className="flex items-start gap-1">
            <div className="min-w-0 flex-1">
              <InlineEdit kind="number" label="Value" value={deal.value} display={deal.value !== null ? money(deal.value, deal.currency) : undefined} readOnly={readOnly} onSave={(next) => save({ value: next === null ? null : Number(next) })} />
            </div>
            {readOnly ? null : (
              <Select aria-label="Currency" value={deal.currency} onChange={(event) => void save({ currency_code: event.target.value }).catch(() => undefined)} className="h-7 w-24 text-xs">
                {CURRENCIES.map((currency) => (
                  <option key={currency.code} value={currency.code}>
                    {currency.code}
                  </option>
                ))}
              </Select>
            )}
          </div>
        </Row>
        <Row label="Date of meeting">
          <DateField label="Date of meeting" value={deal.close_date_est} readOnly={readOnly} onSave={(next) => save({ close_date_est: next })} />
        </Row>
        <Row label="Close date">
          <DateField label="Close date" value={deal.close_date} readOnly={readOnly} onSave={(next) => save({ close_date: next })} />
        </Row>
        <Row label="Committed">
          <label className="flex min-h-7 items-center gap-2 py-1 text-sm text-fg">
            <input type="checkbox" className="size-3.5 accent-accent" checked={deal.commit} disabled={readOnly} onChange={(event) => void save({ commit_to_deal: event.target.checked }).catch(() => undefined)} />
            {deal.commit ? "Committed to close" : "Not committed"}
          </label>
        </Row>
      </Section>

      <Section title="Qualification">
        <Row label="Priority">
          <InlineEdit
            kind="select"
            label="Priority"
            emptyLabel="None"
            value={deal.priority}
            options={options?.priorities}
            display={deal.priority ? <Tag color={colorOf(options?.priorities, deal.priority)}>{deal.priority}</Tag> : undefined}
            readOnly={readOnly}
            onSave={(next) => save({ priority_tag: next })}
          />
        </Row>
        {pick("health", "Health", options?.healths, deal.health)}
        {pick("geography", "Geography", options?.geographies, deal.geography)}
        {pick("source", "Source", options?.sources, deal.source)}
        {pick("meeting_booked_with", "Meeting with", options?.meeting_with, deal.meeting_booked_with, "Their level")}
        {pick("meeting_booked_from", "Booked from", options?.meeting_from, deal.meeting_booked_from, "The channel")}
        <Row label="Use cases">
          <ChoicesField
            label="Use cases"
            values={deal.use_case}
            choices={options?.use_cases ?? []}
            readOnly={readOnly}
            onSave={(next) => {
              const added = next.filter((item) => !deal.use_case.includes(item));
              return save({ use_case: next }).then(() => (added.length && deal.account ? addToAccount(deal.account.id, added).catch(() => undefined) : undefined));
            }}
          />
        </Row>
      </Section>

      <Section title="Marketing">
        <Row label="Marketing lead">
          <label className="flex min-h-7 items-center gap-2 py-1 text-sm text-fg">
            <input
              type="checkbox"
              className="size-3.5 accent-accent"
              checked={deal.is_marketing_lead}
              disabled={readOnly}
              onChange={(event) => void save({ is_marketing_lead: event.target.checked, ...(event.target.checked ? {} : { marketing_source: null }) }).catch(() => undefined)}
            />
            {deal.is_marketing_lead ? "Yes" : "No"}
          </label>
        </Row>
        {deal.is_marketing_lead ? (
          <>
            <Row label="Channel">
              <InlineEdit
                kind="select"
                label="Marketing channel"
                emptyLabel="Pick the channel"
                value={base || null}
                options={options?.marketing_sources}
                display={base ? labelOf(options?.marketing_sources, base) : undefined}
                readOnly={readOnly}
                onSave={(next) => save({ marketing_source: next === "events" || next === "other" ? `${next}:` : next })}
              />
            </Row>
            {base === "events" ? (
              <Row label="Event">
                <InlineEdit kind="select" label="Event" emptyLabel="Pick the event" value={detail || null} options={(options?.events ?? []).map((event) => ({ value: event, label: event }))} readOnly={readOnly} onSave={(next) => save({ marketing_source: `events:${next ?? ""}` })} />
              </Row>
            ) : base === "other" ? (
              <Row label="Which">
                <InlineEdit label="Channel detail" value={detail || null} readOnly={readOnly} onSave={(next) => save({ marketing_source: `other:${next ?? ""}` })} />
              </Row>
            ) : null}
          </>
        ) : null}
      </Section>

      <Section title="Tags and email">
        <Row label="Tags">
          <TagsField tags={deal.tags} readOnly={readOnly} onSave={(tags) => save({ tags })} />
        </Row>
        <Row label="CC to log email">
          <CcAddress address={deal.email_cc_address} />
        </Row>
      </Section>
    </div>
  );
}
