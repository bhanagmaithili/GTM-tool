import { Link } from "react-router-dom";

import type { CampaignRef } from "@/shared/api/generated/model";

/**
 * Which campaign they are in and how far along (20 Nov 2026): its name, the step of how many, how many are done, and whose it is. One line per campaign, as an AE
 * and an SDR can each run one; another workspace's is named by its workspace and isn't a link.
 */
export function CampaignLine({ campaign, back }: { campaign: CampaignRef; back?: object }) {
  const where = campaign.step && campaign.of ? `step ${campaign.step} of ${campaign.of}` : campaign.status;
  const rest = [where, `${campaign.done} done`, campaign.rep].filter(Boolean).join(" · ");
  return (
    <span className="max-w-64 truncate text-xs text-fg-muted" title={`${campaign.name} · ${rest}`}>
      {campaign.here && campaign.sequence_id ? (
        <Link to={`/sequences/${campaign.sequence_id}`} state={back} onClick={(event) => event.stopPropagation()} className="text-fg hover:underline">
          {campaign.name}
        </Link>
      ) : (
        <span className="text-fg">{campaign.name}</span>
      )}
      {" · "}
      {rest}
    </span>
  );
}
