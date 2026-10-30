import type { HomeKind } from "@/shared/session/roles";
import { MarketingPulse } from "./MarketingPulse";
import { SalesPulse } from "./SalesPulse";

/**
 * What a leader sees at the top of My day instead of a rep's weekly targets (owner, 2026-10-29): the Head of Sales and
 * the admins see the team, the Head of Marketing sees inbound, the CEO and the superadmins see both, the company view.
 */
export function LeaderHome({ kind }: { kind: Exclude<HomeKind, "rep"> }) {
  if (kind === "marketing_head") return <MarketingPulse />;
  if (kind === "company") {
    return (
      <div className="flex flex-col gap-6">
        <SalesPulse />
        <MarketingPulse compact />
      </div>
    );
  }
  return <SalesPulse />;
}
