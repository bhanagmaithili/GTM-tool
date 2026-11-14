import { ContainsFilter } from "./ContainsFilter";

/** The one Designation filter (job title) for every list of people: a text box, "Designation contains vice president". VP, SVP and EVP match too. */
export function DesignationFilter({ value, onChange, label = "Designation" }: { value: string; onChange: (value: string) => void; label?: string }) {
  return <ContainsFilter value={value} onChange={onChange} label={label} placeholder="e.g. vice president" />;
}
