/**
 * "How we count" for Partnerships' figures: what each partner number is made of. Sales figures keep their own texts
 * (analytics/HowWeCount.tsx, the pipeline summary); these describe the partner pipeline, its p_* stages and its team target.
 */
export const PARTNER_COUNT: Record<string, string> = {
  closeDateTotal: "Open partner deals whose close date falls in the period, at their first-year ACV where they have one, else their value. A deal with neither yet counts as 0.",
  closeDatePassed: "Open partner deals whose close date is already behind us. Move them on or set a new date, or the periods ahead are understated.",
  closeDateMissing: "Open partner deals with no close date: they are in no period. Add a date when the partner gives you one.",
  closeDateByStage: "Each partner stage from Identified to Active, in pipeline order, even when nothing closes in it. On hold, Lost, Not a fit and Dormant are not open, so they are left out.",
  closeDateByAe: "Each AE's open partner deals closing in the period, split by partner stage. A deal with no AE shows as No AE.",
  pipelineActive: "Partner deals in the stages the partner pipeline counts as active: Identified through Active.",
  pipelineInactive: "Partner deals On hold, Lost, Not a fit or Dormant.",
  pipelineTofu: "Early talks: Identified, Meeting scheduled, Meeting done and Partner fit confirmed (as set in Settings > Pipeline for Partnerships).",
  pipelineMofu: "The pilot and the agreement: Pilot scoping, Pilot live and Partner agreement.",
  pipelineBofu: "Signed partners: Signed, Enabled and Active.",
  pipelineTotal: "Every partner deal matching the filters.",
  noDate: "Open partner deals in stages that show a close date, without one.",
  closePassed: "Open partner deals in stages that show a close date, where it is in the past.",
  committed: "Open partner deals the AE has committed to closing.",
  partnersSourced: "Partner accounts the research found in this window. Sales accounts are never counted.",
  partnersApproved: "Of the partner accounts reviewed in this window, the ones approved.",
  milestone: "Partner deals that reached this stage in the window, counted once each. 'There now' is the deals sitting in it today.",
  brought: "Sales deals a partner sourced, influenced or co-sold. Won is closed won; open is still in the Sales pipeline. Only sourced and co-sold wins count toward the team target.",
  target: "Straight-line pace over the target period. Credited: a partner-sourced or co-sold Sales deal when it is won, and a partner deal when it reaches Signed with a value, at first-year ACV where it has one.",
};

/** The pipeline summary's hover for a card or toggle, from the Partnerships list (key as in PipelineSummary). */
export const PARTNER_SUMMARY_HINTS: Record<string, string> = {
  active: PARTNER_COUNT.pipelineActive,
  inactive: PARTNER_COUNT.pipelineInactive,
  tofu: PARTNER_COUNT.pipelineTofu,
  mofu: PARTNER_COUNT.pipelineMofu,
  bofu: PARTNER_COUNT.pipelineBofu,
  total: PARTNER_COUNT.pipelineTotal,
  overdue_close: PARTNER_COUNT.closePassed,
  missing_close: PARTNER_COUNT.noDate,
  committed: PARTNER_COUNT.committed,
};
