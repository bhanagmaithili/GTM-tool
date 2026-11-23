import { AccountPicker } from "@/features/accounts/AccountPicker";
import { DealCreditRows } from "@/features/plan/DealCreditRows";
import type { DealDetail, DealOptions, TeamMember } from "@/shared/api/generated/model";
import { channelFor, channelLabel, parseChannel, secondChoices, secondKind, serializeChannel } from "@/shared/lib/channels";
import { CURRENCIES, money } from "@/shared/lib/money";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { usePageWorkspace } from "@/shared/session/workspace";
import { InlineEdit, Select, Tag } from "@/shared/ui";
import { ChoicesField, DateField, OwnerField, Row, Section } from "./DealFields";
import { DealTagsField } from "./DealTagsField";
import { chosenSources, isChosenSource, sourceLabel } from "./dealSignals";
import { addToAccount } from "./useMoveDeal";
import { useOwnerSync } from "./useOwnerSync";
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
  const partner = usePageWorkspace() === "partner" || deal.stage.startsWith("p_");
  const owners = useOwnerSync(deal, team, save);
  const pick = (field: "priority_tag" | "geography" | "meeting_booked_with" | "meeting_booked_from", label: string, list: { value: string; label: string }[] | undefined, value: string | null, empty = "Not set") => (
    <Row label={label}>
      <InlineEdit kind="select" label={label} emptyLabel={empty} value={value} options={list} display={value ? labelOf(list, value) : undefined} readOnly={readOnly} onSave={(next) => save({ [field]: next })} />
    </Row>
  );
  const sources = options?.marketing_sources;
  const { base, detail } = parseChannel(deal.marketing_source);
  const channel = channelFor(sources, base);
  const second = secondKind(channel, detail);
  const saveSource = (nextBase: string | null, nextDetail = "") => save({ marketing_source: serializeChannel(nextBase ?? "", nextDetail, sources) || null });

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
          <OwnerField label="AE" role="ae" person={deal.owner} team={team} readOnly={readOnly} onPick={(id) => owners.pick("assigned_to_id", id)} />
        </Row>
        <Row label="SDR">
          <OwnerField label="SDR" role="sdr" person={deal.sdr} team={team} readOnly={readOnly} onPick={(id) => owners.pick("sdr_id", id)} />
        </Row>
        {owners.dialog}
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
        <DealCreditRows deal={deal} canEdit={canEdit} />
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
        {pick("geography", "Geography", options?.geographies, deal.geography)}
        <Row label="Source">
          <InlineEdit
            kind="select"
            label="Source"
            emptyLabel="Let the CRM work it out"
            value={isChosenSource(deal.source) ? deal.source : null}
            options={chosenSources(options?.sources)}
            display={sourceLabel(options?.sources, deal.source)}
            readOnly={readOnly}
            onSave={(next) => save({ source: next })}
          />
        </Row>
        {/* Named by the partnerships team on a deal a partner brought or helped with (spec 46.4). Sales sees only the name. */}
        {deal.partner ? (
          <Row label="Partner">
            <span className="py-1 text-sm text-fg">{deal.partner}</span>
          </Row>
        ) : null}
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
        {deal.first_touch_asset ? (
          <Row label="First-touch asset">
            <span className="flex min-h-7 flex-col justify-center py-1 text-sm text-fg">
              {deal.first_touch_asset_title ?? deal.first_touch_asset}
              {deal.first_touch_asset_title && deal.first_touch_asset_title !== deal.first_touch_asset ? <span className="break-all text-xs text-fg-muted">{deal.first_touch_asset}</span> : null}
            </span>
          </Row>
        ) : null}
        {deal.is_marketing_lead ? (
          <>
            <Row label="Channel">
              <InlineEdit
                kind="select"
                label="Marketing channel"
                emptyLabel="Pick the channel"
                value={base || null}
                options={sources}
                display={base ? channelLabel(base, sources) : undefined}
                readOnly={readOnly}
                onSave={(next) => saveSource(next)}
              />
            </Row>
            {second === "text" ? (
              <Row label="Which">
                <InlineEdit label="Channel detail" value={detail || null} readOnly={readOnly} onSave={(next) => saveSource(base, next ?? "")} />
              </Row>
            ) : second !== "none" ? (
              <Row label={second === "event" ? "Event" : "Option"}>
                <InlineEdit
                  kind="select"
                  label={second === "event" ? "Event" : `${channel?.label ?? "Channel"} option`}
                  emptyLabel={second === "event" ? "Pick the event" : "Pick the option"}
                  value={detail || null}
                  options={secondChoices(channel, options?.events, detail).map((choice) => ({ value: choice, label: choice }))}
                  readOnly={readOnly}
                  onSave={(next) => saveSource(base, next ?? "")}
                />
              </Row>
            ) : null}
          </>
        ) : null}
      </Section>

      <Section title={partner ? "ISV and tags" : "Tags"}>
        {partner ? (
          <Row label="ISV">
            <InlineEdit label="ISV" emptyLabel="Add the ISV" value={deal.isv ?? null} readOnly={readOnly} onSave={(next) => save({ qualification: { isv: next?.trim() || null } })} />
          </Row>
        ) : null}
        <Row label="Tags">
          <DealTagsField tags={deal.tags} known={options?.tags ?? []} readOnly={readOnly} onSave={(tags) => save({ tags })} />
        </Row>
      </Section>
    </div>
  );
}
