import type { EventView, RuleAudience, RuleBody, RuleView } from "@/shared/api/generated/model";

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const HIGH_INTENT = "intent.high_trigger";
export const DEMOS = "demos.digest";

export const BLANK_RULE: RuleBody = {
  name: "", event: HIGH_INTENT, enabled: true, exclusive: false, filters: {}, chat_space_id: null, chat_space_by_workspace: {}, send_email: false, recipients: {}, tags: {}, timing: "instant",
  schedule: { time: "09:00", timezone: "America/Los_Angeles", weekday: 0 }, dedupe_hours: 0, followup_hours: null, chat_template: "", email_subject: "", email_template: "",
}; // prettier-ignore

/** The fields a rule saves, and none of what's only shown. */
export function bodyOf(rule: RuleView | null): RuleBody {
  if (!rule) return BLANK_RULE;
  return {
    name: rule.name, event: rule.event, enabled: rule.enabled, exclusive: rule.exclusive, filters: rule.filters ?? {}, chat_space_id: rule.chat_space_id ?? null, chat_space_by_workspace: rule.chat_space_by_workspace ?? {}, send_email: rule.send_email, recipients: rule.recipients ?? {}, tags: rule.tags ?? {}, timing: rule.timing,
    schedule: rule.schedule ?? BLANK_RULE.schedule, dedupe_hours: rule.dedupe_hours ?? 0, followup_hours: rule.followup_hours ?? null, chat_template: rule.chat_template ?? "", email_subject: rule.email_subject ?? "", email_template: rule.email_template ?? "",
  }; // prettier-ignore
}

export function parseEmailList(text: string): string[] {
  return text.split(/[\s,;]+/).map((part) => part.trim()).filter(Boolean);
}

/** What's still missing before a rule can be saved, or null. */
export function ruleProblem(draft: RuleBody, builtIn = false): string | null {
  if (!draft.name.trim()) return "Give the rule a name";
  const hasChat = Boolean(draft.chat_space_id) || Object.values(draft.chat_space_by_workspace ?? {}).some(Boolean);
  if (!hasChat && !draft.send_email) return "Pick a chat space, email, or both";
  if (draft.event === DEMOS || builtIn) return null;
  if (hasChat && !draft.chat_template?.trim()) return "Write the chat message";
  if (draft.send_email && !(draft.email_subject?.trim() && draft.email_template?.trim())) return "Write the email's subject and message";
  return null;
}

export type AudienceKey = keyof Pick<RuleAudience, "owner" | "ae" | "reviewers" | "attendees" | "fallback">;

export const AUDIENCE: { key: AudienceKey; label: string; events?: string[] }[] = [
  { key: "owner", label: "The owner: AE, else SDR, else the fallback list", events: [HIGH_INTENT] },
  { key: "ae", label: "The AE only", events: [HIGH_INTENT] },
  { key: "reviewers", label: "The section's reviewers" },
  { key: "attendees", label: "Beacon people going to the event", events: ["event.pre_alert"] },
  { key: "fallback", label: "The fallback list" },
];

export function audienceFor(event: string) {
  return AUDIENCE.filter((option) => !option.events || option.events.includes(event));
}

export function tokenHelp(event: EventView | undefined): string {
  return event?.tokens.length ? `You can use ${event.tokens.map((token) => `{${token}}`).join(" ")}. A line whose values are all empty is left out.` : "";
}
