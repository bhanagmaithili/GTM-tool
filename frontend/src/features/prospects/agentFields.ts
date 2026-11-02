import type { ProspectListItem } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";
import { noEmailReason } from "./noEmail";

/** The buying roles the Prospecting Agent and the migration's title rule give someone (spec 20.4). */
export const BUYING_ROLES: { value: string; label: string; color: TagColor }[] = [
  { value: "economic_buyer", label: "Economic buyer", color: "purple" },
  { value: "champion", label: "Champion", color: "green" },
  { value: "second_budget", label: "Second budget", color: "blue" },
  { value: "signer", label: "Signer", color: "teal" },
  { value: "adjacent", label: "Adjacent", color: "gray" },
];

export const PROSPECT_STATES: { value: string; label: string }[] = [
  { value: "ready", label: "Ready" },
  { value: "pending_review", label: "Waiting for review" },
  { value: "rejected", label: "Rejected" },
  { value: "suppressed", label: "Suppressed" },
];

const OUTCOMES: Record<string, string> = {
  no_reply: "No reply",
  replied_positive: "Replied, interested",
  replied_negative: "Replied, not interested",
  opted_out: "Opted out",
  bounced: "Bounced",
  out_of_office: "Out of office",
};

export function historyOutcomeLabel(outcome: string | null | undefined): string | null {
  return outcome && outcome !== "none" ? (OUTCOMES[outcome] ?? outcome) : null;
}

export function roleOf(value: string | null | undefined) {
  return BUYING_ROLES.find((role) => role.value === value);
}

export function prospectStateLabel(value: string | null | undefined): string {
  return PROSPECT_STATES.find((state) => state.value === value)?.label ?? "Not prospected yet";
}

/** Prospecting found their address at another company; Studio's other_company, stored in a shorter word. */
export const EMAIL_ELSEWHERE = "elsewhere";

export interface EmailState {
  /** "Grade A", "Do not contact": what the page says about the address. */
  label: string;
  hint: string;
  /** Campaigns may email it. The server works this out with the same rule the sender uses. */
  sendable: boolean;
}

type EmailFields = Pick<ProspectListItem, "email" | "email_grade" | "email_status" | "email_sendable" | "do_not_contact">;

/** What the page says about an address, in step with what a campaign will do with it. */
export function emailState(p: EmailFields): EmailState {
  const sendable = p.email_sendable;
  if (!p.email) return { label: noEmailReason(p.email_status) ?? "None", hint: "No address yet", sendable };
  if (p.do_not_contact) return { label: "Do not contact", hint: "They're marked do not contact, so nothing goes to them", sendable };
  if (p.email_status === "bounced") return { label: "Bounced", hint: "This address bounced, so campaigns won't email it", sendable };
  if (p.email_status === EMAIL_ELSEWHERE) return { label: "Another company", hint: "This address is at another company, so campaigns won't email it", sendable };
  if (!p.email_grade) return { label: "Grade B", hint: "No grade on file, so it counts as B: campaigns can email it", sendable };
  return sendable
    ? { label: `Grade ${p.email_grade}`, hint: "Campaigns can email it", sendable }
    : { label: `Grade ${p.email_grade}`, hint: "Do not send: campaigns won't email it", sendable };
}
