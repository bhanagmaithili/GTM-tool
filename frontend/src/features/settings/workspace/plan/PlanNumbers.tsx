import { CalendarRange, PhoneCall, Trophy } from "lucide-react";

import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { Input, MultiSelect, Select, type TagColor } from "@/shared/ui";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { MONTHS, type FullPlan } from "./planDefaults";

interface Props {
  plan: FullPlan;
  set: (next: FullPlan) => void;
  disabled: boolean;
}

function Num({ label, hint, value, onChange, min = 0, max = 100000000, unit, disabled }: { label: string; hint?: string; value: number; onChange: (n: number) => void; min?: number; max?: number; unit?: string; disabled: boolean }) {
  return (
    <SettingRow label={label} description={hint}>
      <NumberField label={label} value={value} onChange={onChange} min={min} max={max} unit={unit} disabled={disabled} />
    </SettingRow>
  );
}

/** The SDR plan: points per motion, quota, ramp and the activity gate. */
export function SdrNumbers({ plan, set, disabled }: Props) {
  const s = plan.sdr;
  const sdr = (change: Partial<typeof s>) => set({ ...plan, sdr: { ...s, ...change } });
  const act = (change: Partial<typeof s.activity>) => sdr({ activity: { ...s.activity, ...change } });
  return (
    <SettingsCard title="SDR plan" icon={<PhoneCall aria-hidden className="size-4 text-fg-muted" />} description="Points for qualified first meetings, the monthly quota and the activity behind the gate.">
      {plan.motions.map((m, i) => (
        <SettingRow key={m.key} label={`${m.key} points`} description={m.label}>
          <NumberField label={`${m.key} points`} value={m.points} min={0} max={20} disabled={disabled}
                       onChange={(points) => set({ ...plan, motions: plan.motions.map((x, j) => (j === i ? { ...x, points } : x)) })} />
        </SettingRow>
      ))}
      <Num label="Points a month" value={s.monthly_points} min={1} max={500} onChange={(n) => sdr({ monthly_points: n })} disabled={disabled} />
      <Num label="Points in the ramp month" hint="The quota while a new SDR trains." value={s.ramp_points} max={500} onChange={(n) => sdr({ ramp_points: n })} disabled={disabled} />
      <Num label="Ramp months" value={s.ramp_months} max={12} onChange={(n) => sdr({ ramp_months: n })} disabled={disabled} />
      <Num label="Earn again after" hint="When nothing came of a qualified meeting, the account can earn points again after this long." value={s.reearn_months} min={1} max={24} unit="months" onChange={(n) => sdr({ reearn_months: n })} disabled={disabled} />
      <Num label="Activity gate" hint="The month counts once the SDR reaches this share of the activity targets." value={s.activity_gate} max={100} unit="%" onChange={(n) => sdr({ activity_gate: n })} disabled={disabled} />
      <Num label="Accounts scored a month" value={s.activity.accounts_scored} max={10000} onChange={(n) => act({ accounts_scored: n })} disabled={disabled} />
      <Num label="Touches a month" hint="Emails, calls, LinkedIn and WhatsApp." value={s.activity.touches} max={100000} onChange={(n) => act({ touches: n })} disabled={disabled} />
      <Num label="Dials a month" value={s.activity.dials} max={100000} onChange={(n) => act({ dials: n })} disabled={disabled} />
      <Num label="Qualified meetings a month" value={s.activity.qualified_meetings} max={500} onChange={(n) => act({ qualified_meetings: n })} disabled={disabled} />
    </SettingsCard>
  );
}

/** The AE plan: first-year ACV quota by quarter, ramp, and the activity and pipeline targets behind the gate. */
export function AeNumbers({ plan, set, disabled }: Props) {
  const a = plan.ae;
  const ae = (change: Partial<typeof a>) => set({ ...plan, ae: { ...a, ...change } });
  const quarters = a.quarter_quotas;
  return (
    <SettingsCard title="AE plan" icon={<Trophy aria-hidden className="size-4 text-fg-muted" />} description="First-year ACV quota, a new AE's ramp, and the targets behind the quarterly bonus gate.">
      {quarters.map((q, i) => (
        <Num key={i} label={`Q${i + 1} quota`} value={q} unit="USD" max={100000000} onChange={(n) => ae({ quarter_quotas: quarters.map((x, j) => (j === i ? n : x)), annual_quota: quarters.reduce((sum, x, j) => sum + (j === i ? n : x), 0) })} disabled={disabled} />
      ))}
      <SettingRow label="Year's quota" description="The four quarters added up.">
        <span className="text-sm text-fg tabular-nums">{a.annual_quota.toLocaleString()} USD</span>
      </SettingRow>
      <Num label="No-quota months" hint="A new AE's first months." value={a.ramp.no_quota_months} max={12} onChange={(n) => ae({ ramp: { ...a.ramp, no_quota_months: n } })} disabled={disabled} />
      <Num label="Ramp quarter quota" value={a.ramp.ramp_quarter_quota} unit="USD" onChange={(n) => ae({ ramp: { ...a.ramp, ramp_quarter_quota: n } })} disabled={disabled} />
      <Num label="Qualified first meetings a month" value={a.activity.qualified_first_meetings} max={500} onChange={(n) => ae({ activity: { ...a.activity, qualified_first_meetings: n } })} disabled={disabled} />
      <Num label="…sourced by the AE" value={a.activity.self_sourced_meetings} max={500} onChange={(n) => ae({ activity: { ...a.activity, self_sourced_meetings: n } })} disabled={disabled} />
      <Num label="ROI reviews a month" value={a.activity.roi_reviews} max={100} onChange={(n) => ae({ activity: { ...a.activity, roi_reviews: n } })} disabled={disabled} />
      <Num label="Update the deal within" hint="After a meeting: notes, MEDDPICC, stage, close date and next step." value={a.follow_up_hours} min={1} max={168} unit="hours" onChange={(n) => ae({ follow_up_hours: n })} disabled={disabled} />
      <Num label="Pipeline coverage" hint="Open qualified pipeline as a multiple of next quarter's quota." value={a.pipeline.coverage} max={20} unit="×" onChange={(n) => ae({ pipeline: { ...a.pipeline, coverage: n } })} disabled={disabled} />
      <Num label="New qualified pipeline a month" value={a.pipeline.new_qualified_monthly} unit="USD" onChange={(n) => ae({ pipeline: { ...a.pipeline, new_qualified_monthly: n } })} disabled={disabled} />
      <Num label="Activity gate" value={a.activity_gate} max={100} unit="%" onChange={(n) => ae({ activity_gate: n })} disabled={disabled} />
    </SettingsCard>
  );
}

/** When the year starts, the AE's deadlines on first meetings, when a deal goes to review, and currency rates. */
export function PlanRules({ plan, set, disabled }: Props) {
  const rate = (code: string) => plan.fx_to_usd[code] ?? "";
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const stages = (options?.stages ?? []).filter((stage) => stage.group !== "closed").map((stage) => ({ value: stage.id, label: stage.label, color: stage.color as TagColor }));
  return (
    <SettingsCard title="Calendar and rules" icon={<CalendarRange aria-hidden className="size-4 text-fg-muted" />}>
      <SettingRow label="Fiscal year starts in" description="FY27 is the year that starts in 2027 (April 2027 to March 2028 for an April start).">
        <Select aria-label="Fiscal year starts in" value={plan.fiscal_year_start_month} disabled={disabled} onChange={(e) => set({ ...plan, fiscal_year_start_month: Number(e.target.value) })} className="h-8 w-40">
          {MONTHS.map((m, i) => (
            <option key={m} value={i + 1}>
              {m}
            </option>
          ))}
        </Select>
      </SettingRow>
      <SettingRow label="Qualified pipeline" description="The stages that count as qualified: pipeline coverage, the Qualified pipeline view on the Pipeline page, and the deal review.">
        {disabled ? (
          <span className="text-sm text-fg">{plan.qualified_stages.map((id) => stages.find((stage) => stage.value === id)?.label ?? id).join(", ")}</span>
        ) : (
          <MultiSelect label="Stages" options={stages} value={plan.qualified_stages} onChange={(qualified_stages) => qualified_stages.length && set({ ...plan, qualified_stages })} />
        )}
      </SettingRow>
      <Num label="AE marks a first meeting within" value={plan.qualify_within_days} min={1} max={30} unit="business days" onChange={(n) => set({ ...plan, qualify_within_days: n })} disabled={disabled} />
      <Num label="Unmarked meetings lapse after" hint="An unmarked meeting earns nothing after this, unless its deal reaches a POC." value={plan.qualify_cutoff_days} min={1} max={30} unit="business days" onChange={(n) => set({ ...plan, qualify_cutoff_days: n })} disabled={disabled} />
      <Num label="Deal review after" hint="Days without stage progress before a deal goes to review with the Head of Sales. The deal review alert (Settings → Alerts) waits this long." value={plan.stall_days} min={1} max={365} unit="days" onChange={(n) => set({ ...plan, stall_days: n })} disabled={disabled} />
      <SettingRow label="The gate counts" description="Each activity target must reach the line, or their average must.">
        <Select aria-label="The gate counts" value={plan.gate_rule} disabled={disabled} onChange={(e) => set({ ...plan, gate_rule: e.target.value as FullPlan["gate_rule"] })} className="h-8 w-40">
          <option value="each">Each target</option>
          <option value="average">The average</option>
        </Select>
      </SettingRow>
      {["GBP", "EUR", "INR"].map((code) => (
        <SettingRow key={code} label={`1 ${code} in USD`} description={code === "GBP" ? "Deals in other currencies count toward quota at these rates." : undefined}>
          <Input type="number" step="0.0001" min={0} aria-label={`1 ${code} in USD`} value={rate(code)} disabled={disabled} className="h-8 w-32"
                 onChange={(e) => set({ ...plan, fx_to_usd: { ...plan.fx_to_usd, [code]: Number(e.target.value) || 0 } })} />
        </SettingRow>
      ))}
    </SettingsCard>
  );
}
