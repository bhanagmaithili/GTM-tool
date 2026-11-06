import { MultiSelect } from "@/shared/ui";
import { TAG_LABELS, usePartnerTags } from "./usePartnerTags";

interface Props {
  value: { partner_type: string[]; platform: string[]; tier: string[] };
  onChange: (patch: Partial<{ partner_type: string[]; platform: string[]; tier: string[] }>) => void;
}

/** The partner's own tags, on the Partnerships pipeline only: Sales never renders this, so it never asks for the partner settings. */
export function PartnerPipelineFilters({ value, onChange }: Props) {
  const options = usePartnerTags();
  return (
    <span data-tour="partner-pipeline-filters" className="contents">
      <MultiSelect label={TAG_LABELS.partner_type} options={options.partner_type} value={value.partner_type} onChange={(partner_type) => onChange({ partner_type })} />
      <MultiSelect label={TAG_LABELS.platforms} options={options.platforms} value={value.platform} onChange={(platform) => onChange({ platform })} />
      <MultiSelect label={TAG_LABELS.tier} options={options.tier} value={value.tier} onChange={(tier) => onChange({ tier })} />
    </span>
  );
}
