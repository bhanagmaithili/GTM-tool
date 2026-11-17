import type { InboundLead } from "@/shared/api/generated/model";

export const leadName = (lead: InboundLead) => [lead.first_name, lead.last_name].filter(Boolean).join(" ") || lead.email || "Unnamed lead";

/** How a lead can be accepted: it's already a prospect, its company is an account (marketing or sales), or the company is new. */
export function acceptPath(lead: InboundLead): "existing" | "marketing_account" | "sales_account" | "new" {
  if (lead.prospect) return "existing";
  if (lead.account) return lead.account.marketing ? "marketing_account" : "sales_account";
  return "new";
}

/**
 * Whether accepting may set the account's own AE or SDR when nobody works it yet. On Marketing Inbound's accounts (a
 * marketing account, or the new one) admins and the marketing role may. A sales account may be shared with Marketing
 * Inbound, and its own pair is the sourcing team's, so only an admin sets it there.
 */
export function setsAccountOwner(path: ReturnType<typeof acceptPath>, isAdmin: boolean): boolean {
  return path === "marketing_account" || path === "new" || (path === "sales_account" && isAdmin);
}

/** Where a lead came from: its channel, its form (unless the channel already names it, as an imported event does), and who sent it. */
export function leadOrigin(lead: InboundLead): string[] {
  const channel = lead.channel_label ?? "";
  const form = lead.form && !channel.toLowerCase().endsWith(lead.form.toLowerCase()) ? lead.form : null;
  const sender = lead.source === "website" ? "Website form" : lead.source === "import" ? (lead.sender ? `Imported by ${lead.sender}` : "Imported list") : (lead.sender ?? "API");
  return [channel, form, sender].filter((part): part is string => Boolean(part));
}
