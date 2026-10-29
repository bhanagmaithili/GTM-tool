import type { MyMailboxes } from "@/shared/api/generated/model";
import type { PersonalSync } from "@/shared/api/legacyIntegrations";
import type { TagColor } from "@/shared/ui";
import { guidance } from "./guidance";

export const PHONES_KEY = ["settings-push-devices"];

export type ConnectorKey = "google" | "calendar" | "send" | "phone" | "extension";

export interface Connector {
  key: ConnectorKey;
  title: string;
  /** What it does for you, in one line. */
  does: string;
  tone: TagColor;
  label: string;
  ready: boolean;
  /** The one thing that fixes it: Google's sign-in covers mail, calendar and sending at once. */
  action?: { label: string; kind: "google" | "details" };
}

interface Input {
  sync: PersonalSync | undefined;
  mailboxes: MyMailboxes | undefined;
  /** Phones registered to ring; null while unknown. */
  phones: number | null;
  /** The extension's version when this browser has it, else null. */
  extension: string | null;
}

function google(sync: PersonalSync | undefined, mailboxes: MyMailboxes | undefined): Connector {
  const base = { key: "google" as const, title: "Gmail", does: "Email with prospects logs itself on their timeline, and replies stop sequences." };
  if (!sync?.connected) return { ...base, tone: "gray", label: "Not connected", ready: false, action: { label: "Connect Google", kind: "google" } };
  if (mailboxes?.state === "attention") return { ...base, tone: "amber", label: "A mailbox needs you", ready: false, action: { label: "Reconnect", kind: "google" } };
  const state = guidance(sync, false);
  if (state.tone === "red") return { ...base, tone: "red", label: state.label, ready: false, action: { label: "Reconnect", kind: "google" } };
  // Calendar is its own row; here only whether mail is flowing.
  const label = state.tone === "amber" ? "Connected" : state.label;
  return { ...base, tone: state.tone === "amber" ? "green" : state.tone, label, ready: true };
}

function scope(key: "calendar" | "send", sync: PersonalSync | undefined): Connector {
  const calendar = key === "calendar";
  const base = calendar
    ? { key, title: "Google Calendar", does: "Meetings with prospects show up in Meetings and My day, with prep and notes." }
    : { key, title: "Send from the CRM", does: "Emails you write in the CRM, and sequence steps, go out from your own Gmail." };
  if (!sync?.connected) return { ...base, tone: "gray", label: "Comes with Google", ready: false };
  const allowed = calendar ? sync.has_calendar_scope : sync.has_send_scope;
  if (allowed) return { ...base, tone: "green", label: "Allowed", ready: true };
  return { ...base, tone: "amber", label: "Not allowed yet", ready: false, action: { label: calendar ? "Allow calendar" : "Allow sending", kind: "google" } };
}

export function connectors({ sync, mailboxes, phones, extension }: Input): Connector[] {
  const phone: Connector = {
    key: "phone",
    title: "Your phone",
    does: "Click Call at your desk and your phone rings with the number ready to dial.",
    ...(phones ? { tone: "green", label: phones === 1 ? "1 phone" : `${phones} phones`, ready: true } : { tone: "gray", label: phones === null ? "Checking…" : "Not set up", ready: false, action: { label: "Set it up", kind: "details" } }),
  };
  const chrome: Connector = {
    key: "extension",
    title: "Chrome extension",
    does: "On LinkedIn and company websites: who owns them, one-tap LinkedIn steps, and saving signals.",
    ...(extension ? { tone: "green", label: "Signed in", ready: true } : { tone: "gray", label: "Not installed", ready: false, action: { label: "How to get it", kind: "details" } }),
  };
  return [google(sync, mailboxes), scope("calendar", sync), scope("send", sync), phone, chrome];
}

/** The first thing to fix, for the summary at the top. Connecting Google comes before what it unlocks. */
export function nextStep(list: Connector[]): Connector | undefined {
  return list.find((connector) => !connector.ready && connector.action);
}
