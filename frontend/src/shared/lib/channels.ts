import type { PicklistOption } from "@/shared/api/generated/model";
import { humanize } from "./format";

/*
 * Marketing channels come from the workspace (Settings → Fields & options → Marketing channels). A record
 * stores a channel as its key ("google_ads"), with one of the channel's own options ("linkedin_ads:Q4 Lead Gen"),
 * or with what Events and Other ask for ("events:CS Summit", "other:Partner referral").
 */

type Channels = PicklistOption[] | undefined;

/** What picking a channel asks for next: the event, a description, one of its options, or nothing. */
export type ChannelSecond = "event" | "text" | "option" | "none";

// Channel keys are slugs, so older free text with a colon in it ("Partner: Acme") stays whole.
const KEY = /^[a-z0-9_]+$/;

/** The detail comes back as typed, spaces included, so a description can be typed word by word; see tidyChannel. */
export function parseChannel(value: string | null | undefined): { base: string; detail: string } {
  const text = value ?? "";
  const sep = text.indexOf(":");
  const head = sep > 0 ? text.slice(0, sep).trim() : "";
  if (head && KEY.test(head)) return { base: head, detail: text.slice(sep + 1) };
  return { base: text.trim(), detail: "" };
}

export function channelFor(channels: Channels, base: string): PicklistOption | undefined {
  return base ? channels?.find((channel) => channel.value === base) : undefined;
}

/** The channel a lead's account is filed under. A lead's own channel can be where it came from (the "Website" form), which is not one of
 * the workspace's marketing channels: the server refuses it, so it is filed under Other with that text ("other:Website"). A channel
 * that is in the list, or already carries its option ("linkedin_ads:Q4"), stays as it is. */
export function filedChannel(value: string | null | undefined, channels: Channels): string {
  const text = (value ?? "").trim();
  if (!text) return "other:Website";
  const { base, detail } = parseChannel(text);
  if (detail || !channels || channelFor(channels, base)) return text;
  return `other:${text}`;
}

/** A saved option that has since been removed from the list still shows, so it can be kept or changed. */
export function secondKind(channel: PicklistOption | undefined, detail = ""): ChannelSecond {
  if (!channel) return "none";
  if (channel.flags?.needs_event) return "event";
  if (channel.flags?.needs_detail) return "text";
  return channel.items?.length || detail.trim() ? "option" : "none";
}

/** What the second dropdown offers, with the saved choice first when the list no longer has it. */
export function secondChoices(channel: PicklistOption | undefined, events: string[] | undefined, current: string): string[] {
  const list = secondKind(channel) === "event" ? (events ?? []) : (channel?.items ?? []);
  return current && !list.includes(current) ? [current, ...list] : list;
}

/** As the form holds it while someone types: the detail isn't trimmed here, only when it's checked or saved. */
export function serializeChannel(base: string, detail: string, channels: Channels): string {
  if (!base) return "";
  const kind = secondKind(channelFor(channels, base));
  return kind === "event" || kind === "text" || detail.trim() ? `${base}:${detail}` : base;
}

/** The value to save: the detail trimmed, with its inner spaces collapsed ("other:Partner referral"). */
export function tidyChannel(value: string | null | undefined): string {
  const { base, detail } = parseChannel(value);
  if (!base) return "";
  const text = detail.replace(/\s+/g, " ").trim();
  return text ? `${base}:${text}` : (value ?? "").includes(":") ? `${base}:` : base;
}

/** Why a new lead's channel isn't complete yet, or null: a channel with options needs one picked. */
export function channelProblem(value: string | null | undefined, channels: Channels): string | null {
  const { base, detail } = parseChannel(value);
  const channel = channelFor(channels, base);
  if (!channel) return "Pick the channel they came from";
  if (detail.trim()) return null;
  const kind = secondKind(channel);
  if (kind === "event") return "Pick the event";
  if (kind === "text") return "Say which channel";
  return kind === "option" ? `Pick the ${channel.label} option` : null;
}

export function isChannelComplete(value: string | null | undefined, channels: Channels): boolean {
  return channelProblem(value, channels) === null;
}

/** "LinkedIn Ads · Q4 Lead Gen", "Events · CS Summit", "Google Ads". */
export function channelLabel(value: string | null | undefined, channels: Channels): string {
  const { base, detail } = parseChannel(value);
  if (!base) return "";
  const name = channelFor(channels, base)?.label ?? humanize(base);
  return detail.trim() ? `${name} · ${detail.trim()}` : name;
}

/**
 * Every channel for a filter, each followed by its own options ("LinkedIn Ads", then "LinkedIn Ads · Q4 Lead Gen").
 * Picking a channel matches all of its options; picking an option matches only that one. Events lists the given events.
 */
export function channelFilterOptions(channels: Channels, events: string[] = []): { value: string; label: string }[] {
  return (channels ?? []).flatMap((channel) => {
    const items = channel.flags?.needs_event ? events : channel.flags?.needs_detail ? [] : (channel.items ?? []);
    return [{ value: channel.value, label: channel.label }, ...items.map((item) => ({ value: `${channel.value}:${item}`, label: `${channel.label} · ${item}` }))];
  });
}
