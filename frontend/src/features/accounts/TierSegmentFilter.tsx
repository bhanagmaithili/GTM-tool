import { MultiSelect } from "@/shared/ui";

const ABM_TIER_OPTIONS = [
  { value: "tier_1", label: "Tier 1" },
  { value: "tier_2", label: "Tier 2" },
  { value: "tier_3", label: "Tier 3" },
  { value: "__empty__", label: "Not on the hunt list" },
];
const SEGMENT_OPTIONS = [
  { value: "M1", label: "M1 Enterprise" },
  { value: "M2", label: "M2 Mid-market & SMB" },
  { value: "M4", label: "M4 Support automation" },
  { value: "__empty__", label: "Not set" },
];

export interface TierSegment {
  abm_tier: string[];
  segment: string[];
}

/** The two read-only filters the reports share: the account's ABM tier and its segment (its Sales motion). */
export function TierSegmentFilter({ value, onChange }: { value: TierSegment; onChange: (next: TierSegment) => void }) {
  return (
    <>
      <MultiSelect label="ABM tier" options={ABM_TIER_OPTIONS} value={value.abm_tier} onChange={(abm_tier) => onChange({ ...value, abm_tier })} />
      <MultiSelect label="Segment" options={SEGMENT_OPTIONS} value={value.segment} onChange={(segment) => onChange({ ...value, segment })} />
    </>
  );
}
