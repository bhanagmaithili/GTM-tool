import type { TagColor } from "@/shared/ui";
import type { AdAction, Campaign, CampaignPieces } from "./campaignsApi";

export const PLATFORMS: Record<string, string> = { linkedin: "LinkedIn", google: "Google", reddit: "Reddit" };

export const AD_STATUS: Record<string, { label: string; color: TagColor }> = {
  draft: { label: "Draft on the platform", color: "amber" },
  stand_in: { label: "Stand-in draft: nothing on the platform", color: "gray" },
  paused: { label: "Paused", color: "gray" },
  active: { label: "Active", color: "green" },
};

/** Why 'Create as draft' would be refused, in plain words: the same conditions the server enforces (platform and account, program, audience, a budget cap above zero, every linked Ad copy approved); the server refuses with the same reasons. Empty when nothing stands in the way. */
export function draftBlockers(campaign: Campaign, pieces: CampaignPieces | undefined): string[] {
  const reasons: string[] = [];
  if (!campaign.ad_platform) reasons.push("Pick the ad platform for this campaign.");
  if (!campaign.ad_account_id) reasons.push("Add the ad account it runs in.");
  if (!(campaign.program ?? "").trim()) reasons.push("Give the campaign its program.");
  if (!((campaign.audience_source ?? "").trim() || (campaign.audience_rule ?? "").trim() || campaign.audience_size)) reasons.push("Say who the audience is: its source, its rule or its size.");
  if (campaign.budget_cap == null || Number(campaign.budget_cap) <= 0) reasons.push("Set a budget cap above zero.");
  const total = pieces?.items.length ?? campaign.ad_copy;
  if (total === 0) reasons.push("Link at least one Ad copy piece.");
  else if (!(pieces ? pieces.all_approved : campaign.ad_copy_approved === campaign.ad_copy)) {
    const waiting = pieces ? pieces.items.filter((p) => p.status !== "approved" && p.status !== "posted").length : campaign.ad_copy - campaign.ad_copy_approved;
    reasons.push(`${waiting} of ${total} Ad copy piece${total === 1 ? " is" : "s are"} not approved yet.`);
  }
  if (campaign.ad_external_id || campaign.ad_status === "stand_in") reasons.push("A draft already exists on the platform; a person makes it live there.");
  return reasons;
}

/** Only someone other than the person who asked may confirm a waiting budget write; an admin may confirm their own. */
export const mayConfirm = (action: AdAction, meId: string | undefined, admin: boolean): boolean =>
  action.state === "requested" && Boolean(meId) && (admin || action.requested_by?.id !== meId);
