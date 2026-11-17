import { Megaphone } from "lucide-react";
import { useState } from "react";

import { formatMoney, formatNumber } from "@/shared/lib/format";
import { EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag } from "@/shared/ui";
import { AD_STATUS, PLATFORMS } from "./campaigns";
import { useAdSwitches, useCampaigns } from "./campaignsApi";
import { CampaignDetail } from "./CampaignDetail";

/** Marketing > Campaigns: each campaign with its audience, program, platform and how much of its Ad copy is approved. Nothing is sent or spent from here. */
export function CampaignsPage() {
  const campaigns = useCampaigns();
  const switches = useAdSwitches();
  const p5Cap = switches.data?.p5_campaign_cap;
  const p5Used = campaigns.data?.items.filter((c) => (c.program ?? "").trim().toUpperCase() === "P5" && (c.status === "active" || c.status === "paused")).length ?? 0;
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Megaphone />
          </IconMark>
        }
        title="Campaigns"
        description="Each campaign's audience, program, ad platform and Ad copy. A draft on an ad platform is only made when a person presses the button and every piece is approved."
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        {campaigns.isLoading ? (
          <Skeleton className="h-40" />
        ) : campaigns.error || !campaigns.data ? (
          <ErrorState title="Couldn't load the campaigns" />
        ) : campaigns.data.items.length === 0 ? (
          <EmptyState title="No campaigns yet" description="A campaign made through the Marketing campaigns API shows up here." />
        ) : (
          <>
          {p5Cap ? <p className="text-sm text-fg-muted">P5 (persona ads) campaigns active or paused: {p5Used} of {p5Cap}. An admin changes the limit with the ad switches.</p> : null}
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {campaigns.data.items.map((campaign) => {
              const shown = campaign.ad_status ? AD_STATUS[campaign.ad_status] ?? { label: campaign.ad_status, color: "gray" as const } : null;
              return (
                <li key={campaign.id}>
                  <button type="button" onClick={() => setOpen(campaign.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{campaign.name}</span>
                      {campaign.program ? <Tag color="gray">{campaign.program}</Tag> : null}
                      {shown ? <Tag color={shown.color}>{shown.label}</Tag> : null}
                    </span>
                    <span className="text-sm text-fg-muted">
                      {campaign.ad_platform ? PLATFORMS[campaign.ad_platform] ?? campaign.ad_platform : "No platform yet"}
                      {campaign.audience_size != null ? ` · audience ${formatNumber(campaign.audience_size)}` : ""}
                      {` · Ad copy ${campaign.ad_copy_approved} of ${campaign.ad_copy} approved`}
                      {campaign.budget_cap != null ? ` · cap ${formatMoney(campaign.budget_cap, campaign.currency)}` : ""}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          </>
        )}
      </div>
      {open ? <CampaignDetail id={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}
export default CampaignsPage;
