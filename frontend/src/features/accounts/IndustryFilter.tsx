import { listIndustries } from "@/shared/api/generated/accounts/accounts";
import { TextPickFilter } from "@/features/people/TextPickFilter";
import type { DesignationValue } from "@/features/people/designation";

/** Accounts by their industry text: type words ("software") to list the industries with how many accounts, tick some, or Select all as a rule. */
export function IndustryFilter({ value, onChange }: { value: DesignationValue; onChange: (value: DesignationValue) => void }) {
  return (
    <TextPickFilter
      value={value}
      onChange={onChange}
      label="Industry"
      placeholder="Type an industry, e.g. software"
      noun="industry"
      many="industries"
      unit="accounts"
      cacheKey={["industries"]}
      fetchOptions={async (words) => (await listIndustries(words ? { q: words } : {})).map((o) => ({ text: o.industry, count: o.accounts }))}
    />
  );
}
