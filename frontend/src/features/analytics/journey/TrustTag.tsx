import type { JourneyStepTrust } from "@/shared/api/generated/model";
import { Tag, Tooltip, type TagColor } from "@/shared/ui";

const TAGS: Record<JourneyStepTrust, { label: string; color: TagColor }> = {
  solid: { label: "Solid", color: "green" },
  partial: { label: "Partial", color: "amber" },
  new: { label: "Since 1 Nov", color: "blue" },
};

/** How far a number can be leaned on, with the reason on hover. */
export function TrustTag({ trust, note }: { trust: JourneyStepTrust; note: string }) {
  const tag = TAGS[trust];
  return (
    <Tooltip content={note}>
      <span className="cursor-help">
        <Tag color={tag.color}>{tag.label}</Tag>
      </span>
    </Tooltip>
  );
}
