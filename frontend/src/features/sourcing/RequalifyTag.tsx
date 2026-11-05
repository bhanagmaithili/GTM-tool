import type { ReturnTag } from "@/shared/api/generated/model";
import { Tag, Tooltip } from "@/shared/ui";

/** An account that came back, re-qualified on today's criteria before anything is spent on it (Rakesh, 5 Nov): being checked, or its verdict and why. */
export function RequalifyTag({ tag }: { tag: ReturnTag | null | undefined }) {
  if (!tag) return null;
  if (tag.status === "queued" || tag.status === "checking") return <Tag color="blue">Re-qualifying</Tag>;
  if (tag.status === "failed") return <Tag color="amber">Re-qualify didn't come back</Tag>;
  const label = tag.verdict === "Target" ? "Re-qualified: Target" : tag.verdict === "Needs review" ? (tag.approved ? "Needs review: approved" : "Needs review: verify") : `Re-qualified: ${tag.verdict ?? "no verdict"}`;
  const color = tag.verdict === "Target" || tag.approved ? "green" : tag.verdict === "Non-target" ? "red" : "amber";
  const note = tag.approved ? "Intent watch on." : tag.verdict === "Non-target" ? "Intent watch off; Annie decides." : tag.verdict === "Needs review" ? "No intent watch until Annie approves." : "";
  return (
    <Tooltip content={[tag.reason, note].filter(Boolean).join(" ") || label}>
      <span>
        <Tag color={color}>{label}</Tag>
      </span>
    </Tooltip>
  );
}
