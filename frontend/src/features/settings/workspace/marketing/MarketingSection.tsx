import type { SectionProps } from "@/features/settings/sectionProps";
import { CommunityWatchCard } from "./CommunityWatchCard";

/** Settings for the Marketing workspace. Today: the community watch list. */
export function MarketingSection(_props: SectionProps) {
  return (
    <div className="flex flex-col gap-4" data-tour="marketing-settings">
      <CommunityWatchCard />
    </div>
  );
}
