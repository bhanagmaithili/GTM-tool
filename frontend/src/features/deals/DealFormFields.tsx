import type { ReactElement } from "react";

import { ChannelFields } from "@/features/marketing/ChannelFields";
import type { DealOptions, TeamMember } from "@/shared/api/generated/model";
import { CURRENCIES } from "@/shared/lib/money";
import { canOwn } from "@/shared/lib/owners";
import { Field, Input, Select } from "@/shared/ui";
import { isMqlStage, type DealForm } from "./dealForm";
import { chosenSources } from "./dealSignals";

interface Props {
  form: DealForm;
  setForm: (form: DealForm) => void;
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  tried: boolean;
  stageLabel: string;
  accountPicker: ReactElement;
  /** Partnerships: leaves out what only Sales asks (meeting booked with and from, referral or partner, marketing lead). */
  partner?: boolean;
}

function Choices({ values, empty }: { values: { value: string; label: string }[] | undefined; empty: string }) {
  return (
    <>
      <option value="">{empty}</option>
      {(values ?? []).map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </>
  );
}

export function DealFormFields({ form, setForm, options, team, tried, stageLabel, accountPicker, partner = false }: Props) {
  const set = (patch: Partial<DealForm>) => setForm({ ...form, ...patch });
  const error = (missing: boolean) => (tried && missing ? "Required" : undefined);
  const mql = isMqlStage(stageLabel);
  const people = (team ?? []).filter(canOwn).map((member) => ({ value: member.id, label: member.name }));
  // An SDR can only be an SDR (spec 45.5).
  const aes = (team ?? []).filter((member) => canOwn(member) && member.role !== "sdr").map((member) => ({ value: member.id, label: member.name }));

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <Field label="Deal name" error={error(!form.name.trim())}>
        <Input value={form.name} onChange={(event) => set({ name: event.target.value })} placeholder="Acme – Beacon" />
      </Field>
      <Field label="Account" error={error(!form.account)}>
        {accountPicker}
      </Field>
      <Field label="Stage">
        <Select value={form.stage} onChange={(event) => set({ stage: event.target.value })}>
          {(options?.stages ?? []).map((stage) => (
            <option key={stage.id} value={stage.id}>
              {stage.label}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Priority">
        <Select value={form.priority} onChange={(event) => set({ priority: event.target.value })}>
          <Choices values={options?.priorities} empty="None" />
        </Select>
      </Field>
      <Field label="AE" error={error(!form.ae)}>
        <Select value={form.ae} onChange={(event) => set({ ae: event.target.value })}>
          <Choices values={aes} empty="Pick the AE" />
        </Select>
      </Field>
      <Field label="SDR" error={error(!form.sdr)}>
        <Select value={form.sdr} onChange={(event) => set({ sdr: event.target.value })}>
          <Choices values={people} empty="Pick the SDR" />
        </Select>
      </Field>
      <Field label={mql ? "Date of meeting (optional)" : "Date of meeting"} error={error(!mql && !form.meetingDate)}>
        <Input type="date" value={form.meetingDate} onChange={(event) => set({ meetingDate: event.target.value })} />
      </Field>
      <Field label="Geography">
        <Select value={form.geography} onChange={(event) => set({ geography: event.target.value })}>
          <Choices values={options?.geographies} empty="Not set" />
        </Select>
      </Field>
      {partner ? null : (
        <>
        <Field label={mql ? "Meeting booked with (optional)" : "Meeting booked with"} error={error(!mql && !form.meetingWith)}>
          <Select value={form.meetingWith} onChange={(event) => set({ meetingWith: event.target.value })}>
            <Choices values={options?.meeting_with} empty="Their level" />
          </Select>
        </Field>
        <Field label={mql ? "Meeting booked from (optional)" : "Meeting booked from"} error={error(!mql && !form.meetingFrom)}>
          <Select value={form.meetingFrom} onChange={(event) => set({ meetingFrom: event.target.value })}>
            <Choices values={options?.meeting_from} empty="The channel" />
          </Select>
        </Field>
        <Field label="Referral or partner" hint="Only if that's how it came. The CRM works out any other source.">
          <Select value={form.source} onChange={(event) => set({ source: event.target.value })}>
            <Choices values={chosenSources(options?.sources)} empty="Neither" />
          </Select>
        </Field>
        </>
      )}
      <Field label="Value">
        <div className="flex gap-2">
          <Input type="number" min="0" inputMode="decimal" value={form.value} onChange={(event) => set({ value: event.target.value })} placeholder="Optional" />
          <Select aria-label="Currency" value={form.currency} onChange={(event) => set({ currency: event.target.value })} className="w-24">
            {CURRENCIES.map((currency) => (
              <option key={currency.code} value={currency.code}>
                {currency.code}
              </option>
            ))}
          </Select>
        </div>
      </Field>
      {partner ? null : (
        <>
        <div className="flex flex-col gap-1.5">
          <label className="flex items-center gap-2 pt-6 text-sm text-fg">
            <input type="checkbox" className="size-3.5 accent-accent" checked={form.marketing} onChange={(event) => set({ marketing: event.target.checked, marketingSource: "" })} />
            Marketing lead
          </label>
        </div>
        {form.marketing ? (
          <ChannelFields
            label="Marketing source"
            value={form.marketingSource}
            onChange={(marketingSource) => set({ marketingSource })}
            channels={options?.marketing_sources}
            events={options?.events}
            invalid={tried}
          />
        ) : null}
        </>
      )}
    </div>
  );
}
