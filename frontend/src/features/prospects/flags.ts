import type { ProspectListItem } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";

export type FlagKey = "dnc" | "may_have_left" | "waiting_review" | "rejected" | "cooldown" | "check_mapping";

export type FlagFields = Pick<ProspectListItem, "do_not_contact" | "prospect_status" | "email_status" | "cooldown_until" | "domain_mismatch" | "buying_role"> & {
  do_not_contact_reason?: string | null;
  left_company_suspected?: boolean;
};

/** In order of what a rep most needs to know. Do not contact always wins. */
export function flagsOf(p: FlagFields, now: Date, { reviewer }: { reviewer: boolean }): FlagKey[] {
  const flags: FlagKey[] = [];
  if (p.do_not_contact) flags.push("dnc");
  if (p.email_status === "elsewhere" || p.left_company_suspected) flags.push("may_have_left");
  if (p.prospect_status === "pending_review") flags.push("waiting_review");
  if (p.prospect_status === "rejected") flags.push("rejected");
  if (p.cooldown_until && new Date(p.cooldown_until) > now) flags.push("cooldown");
  if (p.domain_mismatch && reviewer) flags.push("check_mapping");
  return flags;
}

export function flagInfo(key: FlagKey, p: FlagFields): { label: string; color: TagColor; hint: string } {
  switch (key) {
    case "dnc":
      return { label: "Do not contact", color: "red", hint: p.do_not_contact_reason || "Don't call or email them." };
    case "may_have_left":
      return { label: "May have left", color: "amber", hint: "Their email is at another company: check they still work there. Campaigns won't email it." };
    case "waiting_review":
      return { label: "Waiting for review", color: "amber", hint: p.buying_role === "adjacent" ? "Adjacent role: a person approves them. No campaign drafts until then." : "No campaign drafts until someone approves them." };
    case "rejected":
      return { label: "Rejected", color: "gray", hint: "Someone turned them down, so they get no campaign drafts." };
    case "cooldown":
      return { label: "Cool-down", color: "blue", hint: "They were emailed recently, so no new campaign starts until the date passes." };
    case "check_mapping":
      return { label: "Check mapping", color: "amber", hint: "Their email's domain isn't one of the account's. Check they're on the right account." };
  }
}
