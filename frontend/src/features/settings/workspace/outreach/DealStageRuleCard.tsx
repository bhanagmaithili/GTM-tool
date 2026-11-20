import { CalendarClock } from "lucide-react";

import { useGetDealStageRule } from "@/shared/api/generated/outreach/outreach";
import { formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { ErrorState, Skeleton, Tag } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const campaigns = (count: number) => `${formatNumber(count)} ${count === 1 ? "campaign" : "campaigns"}`;

/**
 * The demo and Qualified lead rule for campaigns (20 Nov 2026), for admins: whether it is on, and what it would do if it ran now. It changes live campaigns by
 * itself, so it is off until Rakesh turns it on, and there is no switch here on purpose: this card only counts.
 */
function Counts() {
  const query = useGetDealStageRule();
  if (query.isLoading) return <Skeleton className="h-40" />;
  if (query.error || !query.data) return <ErrorState title="The demo rule's count didn't load" />;
  const found = query.data;
  const more = found.capped ? " or more" : "";
  return (
    <SettingsCard
      title="Demo and Qualified lead rule"
      icon={<CalendarClock aria-hidden className="size-4 text-fg-muted" />}
      description="When a deal reaches Demo scheduled, the campaigns of the people on that deal pause and their colleagues' carry on. When it reaches Qualified lead, every campaign still open at the account ends. A cancelled demo resumes nothing: the rep gets a task."
    >
      <SettingRow label="The rule is" description="Off until Rakesh turns it on. Nothing on this page turns it on: it only counts.">
        <Tag color={found.on ? "green" : "gray"}>{found.on ? "On" : "Off"}</Tag>
      </SettingRow>
      <SettingRow label={found.on ? "At its next run it will pause" : "If it ran now it would pause"} description="Running campaigns of people on a deal at Demo scheduled.">
        <span className="text-sm text-fg tabular-nums">{campaigns(found.would_pause) + more}</span>
      </SettingRow>
      <SettingRow label={found.on ? "and end" : "and it would end"} description="Campaigns still open at accounts with a deal at Qualified lead or later.">
        <span className="text-sm text-fg tabular-nums">{campaigns(found.would_end) + more}</span>
      </SettingRow>
      <SettingRow label="Resume tasks it would raise" description="Campaigns it paused whose demo was cancelled or whose deal moved back.">
        <span className="text-sm text-fg tabular-nums">{formatNumber(found.would_ask)}</span>
      </SettingRow>
      <SettingRow label="Accounts" description="How many accounts those campaigns are at.">
        <span className="text-sm text-fg tabular-nums">{formatNumber(found.accounts)}</span>
      </SettingRow>
      {found.partner ? (
        <>
          <SettingRow label="Partnerships: the rule is" description="Partnerships has its own rule and its own switch, off until Rakesh turns it on: a partner deal at Partner fit confirmed ends the Partnerships campaigns still open at the account. Sales campaigns there are left alone, and no campaign is paused.">
            <Tag color={found.partner.on ? "green" : "gray"}>{found.partner.on ? "On" : "Off"}</Tag>
          </SettingRow>
          <SettingRow label={found.partner.on ? "Partnerships: at its next run it will end" : "Partnerships: if it ran now it would end"} description="Partnerships campaigns still open at accounts with a partner deal at Partner fit confirmed or later.">
            <span className="text-sm text-fg tabular-nums">
              {campaigns(found.partner.would_end) + (found.partner.capped ? " or more" : "")} at {formatNumber(found.partner.accounts)} {found.partner.accounts === 1 ? "account" : "accounts"}
            </span>
          </SettingRow>
        </>
      ) : null}
    </SettingsCard>
  );
}

export function DealStageRuleCard() {
  const { data: me } = useMe();
  return me?.is_admin ? <Counts /> : null;
}
