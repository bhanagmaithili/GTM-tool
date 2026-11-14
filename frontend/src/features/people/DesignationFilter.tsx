import { listDesignations } from "@/shared/api/generated/prospects/prospects";
import { TextPickFilter } from "./TextPickFilter";
import type { DesignationScope, DesignationValue } from "./designation";

interface Props extends DesignationScope {
  value: DesignationValue;
  onChange: (value: DesignationValue) => void;
  label?: string;
}

/** The one Designation filter (job title) for every list of people. */
export function DesignationFilter({ value, onChange, sequence_id, label = "Designation" }: Props) {
  return (
    <TextPickFilter
      value={value}
      onChange={onChange}
      label={label}
      placeholder="Type a title, e.g. vice president"
      noun="designation"
      many="titles"
      unit="people"
      cacheKey={["designations", sequence_id ?? null]}
      fetchOptions={async (words) => (await listDesignations({ ...(words ? { q: words } : {}), ...(sequence_id ? { sequence_id } : {}) })).map((o) => ({ text: o.title, count: o.people }))}
    />
  );
}
