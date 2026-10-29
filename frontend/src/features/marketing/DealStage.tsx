import { Link } from "react-router-dom";

import type { LiveDeal } from "@/shared/api/generated/model";
import { Tag } from "@/shared/ui";

/** Where the lead's deal is now, linked to the deal; a lead with no deal yet shows nothing. */
export function DealStage({ deal, won }: { deal: LiveDeal | null | undefined; won: boolean }) {
  if (!deal) return null;
  const color = deal.stage_group === "active" ? "blue" : won ? "green" : "gray";
  return (
    <Link to={`/deals/${deal.id}`} title={`${deal.name}: ${deal.stage_label}`} className="shrink-0 rounded-md hover:opacity-80">
      <Tag color={color}>{deal.stage_label}</Tag>
    </Link>
  );
}
