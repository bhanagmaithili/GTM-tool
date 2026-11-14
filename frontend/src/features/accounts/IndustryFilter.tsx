import { ContainsFilter } from "@/features/people/ContainsFilter";

/** Accounts by their industry text: "Industry contains software". */
export function IndustryFilter({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return <ContainsFilter value={value} onChange={onChange} label="Industry" placeholder="e.g. software" />;
}
