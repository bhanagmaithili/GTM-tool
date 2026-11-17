import { ClipboardList, Linkedin, Mail, MailCheck, MessageCircle, MessageSquare, Phone, Send, Video, type LucideIcon } from "lucide-react";

import type { StepIn, StepInCondition, StepInKind } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";

/** A step being edited: what's saved, plus a key that stays with it when it moves. */
export type DraftStep = StepIn & { key: string };

export type ChoiceId = "email" | "review" | "call" | "linkedin" | "connect" | "whatsapp" | "imessage" | "video_pitch" | "task" | "instantly";

/** What the "+" offers: seven kinds of step in three groups. Email comes twice: on its own, or checked first. */
export interface Choice {
  id: ChoiceId;
  kind: StepInKind;
  label: string;
  hint: string;
  group: "Emails" | "Tasks for you" | "Hand-off";
  icon: LucideIcon;
}

export const CHOICES: Choice[] = [
  { id: "email", kind: "email", label: "Automatic email", hint: "Sent from your Gmail in their business hours.", group: "Emails", icon: Mail },
  { id: "review", kind: "email", label: "Email to check first", hint: "Waits on your My day until you read it and send it.", group: "Emails", icon: MailCheck },
  { id: "call", kind: "call", label: "Call", hint: "A call on your My day, with your talking points.", group: "Tasks for you", icon: Phone },
  { id: "linkedin", kind: "linkedin", label: "LinkedIn", hint: "Connect or message them, then log it.", group: "Tasks for you", icon: Linkedin },
  { id: "whatsapp", kind: "whatsapp", label: "WhatsApp", hint: "A message you send from your phone, then log.", group: "Tasks for you", icon: MessageCircle },
  { id: "task", kind: "task", label: "Other task", hint: "Anything else: research, a video, a gift.", group: "Tasks for you", icon: ClipboardList },
  { id: "instantly", kind: "instantly", label: "Add to an Instantly campaign", hint: "Instantly emails them from your sending domains.", group: "Hand-off", icon: Send },
];

/** A reviewed campaign's steps: nothing goes on its own, and nothing hands off to Instantly. */
export const REVIEWED_CHOICES: Choice[] = [
  { id: "email", kind: "email", label: "Email", hint: "Drafted for each person. You check it before it goes.", group: "Emails", icon: MailCheck },
  { id: "call", kind: "call", label: "Call", hint: "A call on your My day and Review & send.", group: "Tasks for you", icon: Phone },
  { id: "connect", kind: "linkedin", label: "LinkedIn connect", hint: "A connection request, with a short note you check.", group: "Tasks for you", icon: Linkedin },
  { id: "linkedin", kind: "linkedin", label: "LinkedIn message", hint: "A message you check, usually once they've accepted.", group: "Tasks for you", icon: Linkedin },
  { id: "whatsapp", kind: "whatsapp", label: "WhatsApp", hint: "A message you send yourself. Review & send shows it to copy, then Mark sent.", group: "Tasks for you", icon: MessageCircle },
  { id: "imessage", kind: "imessage", label: "iMessage", hint: "A text you send from your own phone. Review & send shows it to copy, then Mark sent.", group: "Tasks for you", icon: MessageSquare },
  { id: "video_pitch", kind: "video_pitch", label: "Video pitch", hint: "A short video you record and send yourself, with the message that goes with it.", group: "Tasks for you", icon: Video },
  { id: "task", kind: "task", label: "Other task", hint: "Anything else: research, a video, a gift.", group: "Tasks for you", icon: ClipboardList },
];

export const KIND_ICON: Record<string, LucideIcon> = { email: Mail, call: Phone, linkedin: Linkedin, whatsapp: MessageCircle, imessage: MessageSquare, video_pitch: Video, task: ClipboardList, instantly: Send };
export const KIND_COLOR: Record<string, TagColor> = { email: "blue", call: "green", linkedin: "purple", whatsapp: "teal", imessage: "teal", video_pitch: "orange", task: "gray", instantly: "orange" };
/** The icon chip on a step, in the kind's tag colour. */
export const KIND_TINT: Record<string, string> = {
  email: "bg-tag-blue-bg text-tag-blue-fg",
  call: "bg-tag-green-bg text-tag-green-fg",
  linkedin: "bg-tag-purple-bg text-tag-purple-fg",
  whatsapp: "bg-tag-teal-bg text-tag-teal-fg",
  imessage: "bg-tag-teal-bg text-tag-teal-fg",
  video_pitch: "bg-tag-orange-bg text-tag-orange-fg",
  task: "bg-tag-gray-bg text-tag-gray-fg",
  instantly: "bg-tag-orange-bg text-tag-orange-fg",
};
export const KIND_LABEL: Record<string, string> = { email: "Email", call: "Call", linkedin: "LinkedIn", whatsapp: "WhatsApp", imessage: "iMessage", video_pitch: "Video pitch", task: "Task", instantly: "Instantly" };

export type Condition = NonNullable<StepInCondition>;

export const CONDITIONS: { value: Condition; label: string }[] = [
  { value: "has_phone", label: "they have a phone number" },
  { value: "has_linkedin", label: "they have a LinkedIn profile" },
  { value: "linkedin_connected", label: "they accepted your LinkedIn invite" },
  { value: "no_linkedin_connection", label: "they haven't accepted your LinkedIn invite yet" },
];

export const conditionLabel = (condition: StepIn["condition"]) => CONDITIONS.find((c) => c.value === condition)?.label ?? null;

/** The fields an email or task can fill in for each person (gtm.modules.sequences.vocabulary MERGE_FIELDS). */
export const MERGE_FIELDS = [
  { key: "first_name", label: "First name" },
  { key: "last_name", label: "Last name" },
  { key: "company", label: "Company" },
  { key: "title", label: "Title" },
  { key: "sender_first_name", label: "Your first name" },
  { key: "sender_name", label: "Your name" },
  // Filled only for people started from an event page; blank for anyone else, so the email is held rather than sent with a gap.
  { key: "event_name", label: "Event name" },
  { key: "event_dates", label: "Event dates" },
  { key: "event_stand", label: "Our stand at the event" },
  { key: "event_pass_offer", label: "The pass offer for the event" },
  { key: "last_touch", label: "Your last touch with them" },
  { key: "deal_topic", label: "Their open deal's topic" },
];

const FIELD = /\{\{\s*([a-zA-Z_]+)\s*\}\}/g;
const PIECE = /\{\{\s*ai\s*:\s*([^{}]*?)\s*\}\}/gi;
export const MAX_PIECES = 3;

/** The instructions of a text's AI pieces, {{ai: one sentence about their recent work}}, in order (gtm.modules.sequences.merge). */
export function aiPieces(text: string | null | undefined): string[] {
  return [...(text ?? "").matchAll(PIECE)].map((match) => match[1]);
}

function pieceProblems(text: string | null | undefined): string[] {
  const found = aiPieces(text);
  const out = found.length > MAX_PIECES ? [`A step can have ${MAX_PIECES} AI pieces at most; this has ${found.length}.`] : [];
  if (found.some((instruction) => instruction.length < 5 || instruction.length > 200)) out.push("An AI piece needs an instruction of 5 to 200 characters, like {{ai: one sentence about their recent work}}.");
  return out;
}

export function unknownFields(...texts: (string | null | undefined)[]): string[] {
  const known = new Set(MERGE_FIELDS.map((field) => field.key));
  const found = texts.flatMap((text) => [...(text ?? "").matchAll(FIELD)].map((match) => match[1].toLowerCase()));
  return [...new Set(found)].filter((key) => !known.has(key)).sort();
}

const UNITS: Record<string, [string, string]> = { business_days: ["business day", "business days"], days: ["day", "days"], hours: ["hour", "hours"] };

export function waitText(amount: number, unit: string | undefined): string {
  const [one, many] = UNITS[unit ?? "business_days"] ?? UNITS.business_days;
  return `${amount} ${amount === 1 ? one : many}`;
}

type Timed = Pick<StepIn, "wait_amount" | "wait_unit">;

/** The card's timing line: "Right away", "2 business days later", "Straight after step 2". */
export function timingText(step: Timed, index: number): string {
  const amount = step.wait_amount ?? 0;
  if (amount <= 0) return index === 0 ? "Right away" : `Straight after step ${index}`;
  return `${waitText(amount, step.wait_unit)} later`;
}

/** The day each step lands on when every step before it is done the day it's due; Day 1 is the first sending day. */
export function dayNumbers(steps: Timed[]): number[] {
  let hours = 0;
  return steps.map((step) => {
    const amount = step.wait_amount ?? 0;
    hours += step.wait_unit === "hours" ? amount : amount * 24;
    return 1 + Math.floor(hours / 24);
  });
}

/** What kind of step it is, as a sentence: "Email you check before it sends". */
export function typeText(step: StepIn): string {
  if (step.ai_draft && step.kind === "email") return "Email, drafted for you to check";
  if (step.ai_draft && step.kind === "linkedin") return step.linkedin_category === "connection" ? "LinkedIn connect, drafted for you to check" : "LinkedIn message, drafted for you to check";
  if (step.kind === "email") return step.email_mode === "review" ? "Email you check before it sends" : "Email from your Gmail · sends on its own";
  if (step.kind === "instantly") return "Hand off to Instantly";
  if (step.kind === "whatsapp") return "WhatsApp message";
  if (step.kind === "imessage") return "iMessage";
  if (step.kind === "video_pitch") return "Video pitch";
  if (step.kind === "task") return "Task";
  return KIND_LABEL[step.kind];
}

/**
 * Whether an email goes in the same thread as the emails before it ("Re: …", its own subject unused), as the
 * sender does it: a later email replies unless it's set to start a new thread with a subject of its own.
 */
export function repliesInThread(steps: StepIn[], index: number): boolean {
  const step = steps[index];
  const after = steps.slice(0, index).some((s) => s.kind === "email");
  return step.kind === "email" && after && (step.thread_reply !== false || !step.subject?.trim());
}

/** The line under the type: the subject, the task's title, or what a hand-off does. */
export function detailText(steps: StepIn[], index: number): string | null {
  const step = steps[index];
  if (step.ai_draft && step.goal?.trim()) return step.goal.trim();
  if (step.kind === "email") {
    if (repliesInThread(steps, index)) return "Replies in the same thread";
    const subject = step.subject?.trim();
    return subject ? `“${subject}”` : null;
  }
  if (step.kind === "instantly") return "They join the campaign; the steps below still happen.";
  return step.title?.trim() || null;
}

/** Everything that isn't the default shows on the card. */
export function chips(step: StepIn): string[] {
  const out: string[] = [];
  const condition = conditionLabel(step.condition);
  if (condition) out.push(`Only if ${condition}`);
  if (step.kind === "email" && step.ai_instructions?.trim()) out.push("Zippy writes it for each person");
  if (step.kind === "email" && step.variant_b) out.push("Testing two versions");
  return out;
}

/** What stops this draft going live, per step (gtm.modules.sequences.service.problems). */
export function problemsOf(steps: StepIn[]): string[][] {
  let emailed = false;
  return steps.map((step) => {
    const found: string[] = [];
    if (step.kind === "email" && step.ai_draft) {
      emailed = true;
    } else if (step.kind === "email") {
      if (!step.body?.trim() && !step.ai_instructions?.trim()) found.push("Write the email, or let Zippy write it for each person.");
      if (!emailed && !step.subject?.trim()) found.push("The first email needs a subject.");
      const bad = unknownFields(step.subject, step.body, step.variant_b?.subject, step.variant_b?.body);
      if (bad.length) found.push(`Unknown field${bad.length > 1 ? "s" : ""}: ${bad.map((key) => `{{${key}}}`).join(", ")}.`);
      if (aiPieces(step.subject).length || aiPieces(step.variant_b?.subject).length || aiPieces(step.variant_b?.body).length) found.push("An AI piece goes in the body, not in the subject or a test B.");
      found.push(...pieceProblems(step.body));
      emailed = true;
    } else if (step.kind === "linkedin" && !step.ai_draft) {
      found.push(...pieceProblems(step.notes));
    }
    if (step.kind === "instantly" && !step.instantly_campaign_id?.trim()) found.push("Pick the Instantly campaign.");
    return found;
  });
}

let counter = 0;
export const newKey = () => `step-${Date.now().toString(36)}-${(counter += 1)}`;

/**
 * A new step with sensible defaults: the first starts right away, later ones wait 2 business days, a call or
 * WhatsApp only happens with a phone number, and an email after an email replies in the same thread.
 */
export function newStep(choice: ChoiceId, index: number, reviewed = false): DraftStep {
  const kind = (reviewed ? REVIEWED_CHOICES : CHOICES).find((c) => c.id === choice)?.kind ?? "task";
  const step: DraftStep = { key: newKey(), kind, wait_amount: index === 0 ? 0 : 2, wait_unit: "business_days", thread_reply: true, ai_draft: false };
  if (reviewed && (kind === "email" || kind === "linkedin")) {
    Object.assign(step, { ai_draft: true, goal: "", ...(kind === "email" ? { email_mode: "review", send_via: "gmail_api" } : { linkedin_category: choice === "connect" ? "connection" : "dm", condition: choice === "connect" ? null : "linkedin_connected" }) });
    return step;
  }
  if (kind === "email") Object.assign(step, { email_mode: reviewed || choice === "review" ? "review" : "auto", subject: "", body: "" });
  if (kind === "call" || kind === "whatsapp" || kind === "imessage") step.condition = "has_phone";
  if (kind === "call") step.title = "Call {{first_name}}";
  if (kind === "linkedin") step.title = "Connect with {{first_name}} on LinkedIn";
  if (kind === "whatsapp") step.title = "WhatsApp {{first_name}}";
  if (kind === "imessage") step.title = "iMessage {{first_name}}";
  if (kind === "video_pitch") step.title = "Video pitch for {{first_name}}";
  if (kind === "task") step.title = "";
  return step;
}

/** The saved shape, without the key. */
export function toSaved(step: DraftStep): StepIn {
  const { key: _key, ...rest } = step;
  return rest;
}
