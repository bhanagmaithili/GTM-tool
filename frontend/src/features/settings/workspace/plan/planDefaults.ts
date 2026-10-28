import type { PlanAeRules, PlanSdrRules, PlanSettings } from "@/shared/api/generated/model";

/** The FY27 plan's numbers: what the editor shows for anything a saved version leaves out (the server applies the same defaults). */
export const SDR: Required<Omit<PlanSdrRules, "activity">> & { activity: Required<NonNullable<PlanSdrRules["activity"]>> } = {
  monthly_points: 15,
  ramp_points: 10,
  ramp_months: 1,
  reearn_months: 6,
  bands: [20, 70, 100],
  quarter_bands: [100, 200],
  activity_gate: 80,
  activity: { accounts_scored: 200, touches: 1200, dials: 800, qualified_meetings: 10 },
};

export const AE = {
  annual_quota: 1400000,
  quarter_quotas: [280000, 350000, 350000, 420000],
  ramp: { no_quota_months: 3, ramp_quarter_quota: 175000 },
  gates: [40, 70, 100, 200],
  activity_gate: 80,
  activity: { qualified_first_meetings: 16, self_sourced_meetings: 4, roi_reviews: 3 },
  follow_up_hours: 24,
  pipeline: { coverage: 3, new_qualified_monthly: 400000 },
} satisfies Required<PlanAeRules>;

export type FullPlan = Required<Omit<PlanSettings, "sdr" | "ae">> & { sdr: typeof SDR; ae: typeof AE };

export function fullPlan(settings: PlanSettings): FullPlan {
  const sdr = settings.sdr ?? {};
  const ae = settings.ae ?? {};
  return {
    fiscal_year_start_month: settings.fiscal_year_start_month ?? 1,
    motions: settings.motions ?? [],
    qualify_within_days: settings.qualify_within_days ?? 3,
    qualify_cutoff_days: settings.qualify_cutoff_days ?? 5,
    stall_days: settings.stall_days ?? 30,
    gate_rule: settings.gate_rule ?? "each",
    qualified_stages: settings.qualified_stages ?? [],
    converted_stages: settings.converted_stages ?? [],
    won_stage: settings.won_stage ?? "closed_won",
    fx_to_usd: settings.fx_to_usd ?? { USD: 1 },
    sdr: { ...SDR, ...sdr, activity: { ...SDR.activity, ...sdr.activity } } as typeof SDR,
    ae: {
      ...AE,
      ...ae,
      ramp: { ...AE.ramp, ...ae.ramp },
      activity: { ...AE.activity, ...ae.activity },
      pipeline: { ...AE.pipeline, ...ae.pipeline },
    } as typeof AE,
  };
}

export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
