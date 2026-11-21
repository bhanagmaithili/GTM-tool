import type { TagColor } from "@/shared/ui";

export const RHYTHMS = [
  { value: "weekly", label: "Every week" },
  { value: "monthly", label: "Every month" },
  { value: "custom", label: "Every N days" },
] as const;

export const STEP_KINDS = [
  { value: "theme_request", label: "Give the theme" },
  { value: "agent", label: "Draft" },
  { value: "review", label: "Review" },
  { value: "approve", label: "Approve" },
  { value: "publish", label: "Publish and mark as posted" },
  { value: "share_kit", label: "Share kit: add to the kit and post to Chat" },
  { value: "measure", label: "Measure (after it is posted)" },
] as const;

export const SEQ_STATUS: Record<string, { label: string; color: TagColor }> = {
  draft: { label: "Draft", color: "gray" },
  awaiting_approval: { label: "Awaiting approval", color: "blue" },
  approved: { label: "Approved", color: "green" },
  paused: { label: "Paused", color: "amber" },
};

export const rhythmText = (rhythm: string, days: number | null | undefined) => (rhythm === "custom" ? `Every ${days ?? "?"} days` : (RHYTHMS.find((r) => r.value === rhythm)?.label ?? rhythm));
export const stepLabel = (kind: string) => STEP_KINDS.find((s) => s.value === kind)?.label ?? kind;

export const AGENTS = [
  { value: "", label: "A person writes it" },
  { value: "pipeline", label: "Marketing content pipeline" },
  { value: "sequence_run", label: "Content sequence agent (up to 5 drafts)" },
] as const;

/** What the agent step of a period is at, in words and a colour. */
export const AGENT_STATE: Record<string, { label: string; color: TagColor }> = {
  waiting: { label: "Waiting for the theme", color: "gray" },
  queued: { label: "Drafting in Studio", color: "blue" },
  drafted: { label: "Drafted", color: "green" },
  failed: { label: "Agent failed", color: "red" },
  needs_attention: { label: "Needs attention", color: "amber" },
  package_queued: { label: "Packaging", color: "blue" },
  packaged: { label: "Packaged", color: "green" },
  package_failed: { label: "Packaging failed", color: "amber" },
};

/** An approver is a person or a role someone holds (named in Review and send > Approval settings). The select's value is a user id, or "role:<name>". */
export const APPROVER_ROLES = [
  { value: "product", label: "The product reviewer" },
  { value: "client", label: "The client step" },
  { value: "named_answerer", label: "The named answerer" },
] as const;
export type ApproverRoleName = (typeof APPROVER_ROLES)[number]["value"];

export const approverValue = (id: string | null | undefined, role: string | null | undefined) => (role ? `role:${role}` : (id ?? ""));
export const approverPart = (value: string): { id: string | null; role: ApproverRoleName | null } =>
  value.startsWith("role:") ? { id: null, role: value.slice(5) as ApproverRoleName } : { id: value || null, role: null };

/** What a step without a channel of its own uses: the sequence's channel, named, or a plain "No channel set". */
export const inheritedChannelLabel = (sequenceChannel: string | null | undefined) => (sequenceChannel ? `${sequenceChannel} - from sequence` : "No channel set");
