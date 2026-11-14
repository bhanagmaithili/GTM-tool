import { useState, type ReactNode } from "react";

import { DesignationFilter } from "@/features/people/DesignationFilter";
import { IndustryFilter } from "@/features/accounts/IndustryFilter";
import { termsOf } from "@/features/prospects/searchTerms";
import { TagFilter } from "@/features/tags/TagFilter";
import type { ListPartnerAccountsParams } from "@/shared/api/generated/model";

/**
 * The partner Accounts list's filters that Sales' Accounts list also has: a rep Tag, Industry and Designation (a text box each), and the broad switch for a
 * pasted list of names (a list is matched exactly unless broad). Kept out of PartnerAccountsPage so the page only spreads `params` and renders `controls`.
 */
export function usePartnerExtras(onChange: () => void): {
  params: (query: string) => Partial<ListPartnerAccountsParams>;
  controls: ReactNode;
  broad: boolean;
  setBroad: (next: boolean) => void;
} {
  const [tag, setTag] = useState<string[]>([]);
  const [industry, setIndustry] = useState("");
  const [designation, setDesignation] = useState("");
  const [broad, setBroad] = useState(false);
  const pick = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    onChange();
  };
  return {
    broad,
    setBroad,
    params: (query) => ({
      ...(tag.length ? { tag } : {}),
      ...(industry ? { industry_contains: industry } : {}),
      ...(designation ? { designation_contains: designation } : {}),
      ...(!broad && termsOf(query).length >= 2 ? { exact: true } : {}),
    }),
    controls: (
      <>
        <TagFilter value={tag} onChange={pick(setTag)} />
        <IndustryFilter value={industry} onChange={pick(setIndustry)} />
        <DesignationFilter value={designation} onChange={pick(setDesignation)} />
      </>
    ),
  };
}
