import { useMemo } from "react";

import { useListSettingFields } from "@/shared/api/generated/settings/settings";
import type { MultiSelectOption } from "@/shared/ui";

/** Partnerships' tag lists (spec 46.4a), as Settings > Fields & options > Partnerships keeps them. */
export type PartnerTagField = "partner_type" | "platforms" | "tier" | "motion" | "source";

export const TAG_LABELS: Record<PartnerTagField, string> = {
  partner_type: "Partner type",
  platforms: "Platforms",
  tier: "Tier",
  motion: "Motion",
  source: "Source",
};

export function usePartnerTags(): Record<PartnerTagField, MultiSelectOption[]> {
  const { data: fields } = useListSettingFields({ query: { staleTime: 5 * 60_000 } });
  return useMemo(() => {
    const of = (field: PartnerTagField) =>
      (fields ?? []).find((item) => item.entity === "partner" && item.field === field)?.options.map((option) => ({ value: option.value, label: option.label })) ?? [];
    return { partner_type: of("partner_type"), platforms: of("platforms"), tier: of("tier"), motion: of("motion"), source: of("source") };
  }, [fields]);
}
