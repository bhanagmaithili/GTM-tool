import { useEffect, useMemo, useState } from "react";
import { channelOptionsApi, type ChannelOption } from "./api/events";
import { MARKETING_LEAD_SOURCES, MARKETING_SOURCE_LABELS } from "./dealSources";

// The marketing channel list is saved server-side and editable by anyone. Every
// channel dropdown reads it through this hook; one module-level cache means an
// edit in one place updates all the others on screen immediately.
const DEFAULT_OPTIONS: ChannelOption[] = MARKETING_LEAD_SOURCES.map((s) => ({ value: s.value as string, label: s.label, items: [] }));
let cache: ChannelOption[] | null = null;
let inflight: Promise<void> | null = null;
const listeners = new Set<(options: ChannelOption[]) => void>();

function publish(options: ChannelOption[]) {
  cache = options;
  listeners.forEach((fn) => fn(options));
}

function load(): Promise<void> {
  if (!inflight) {
    inflight = channelOptionsApi
      .list()
      .then((res) => publish(res.options))
      .catch(() => { /* keep the built-in list */ })
      .finally(() => { inflight = null; });
  }
  return inflight;
}

/** Is a marketing channel filled in enough? Its option is required, except for a
 *  channel that has no options yet (then the channel alone is enough). Events and
 *  Other always need their second choice. */
export function isChannelComplete(value: string | null | undefined, options: ChannelOption[]): boolean {
  const text = (value || "").trim();
  if (!text) return false;
  const sep = text.indexOf(":");
  const key = sep > 0 ? text.slice(0, sep) : text;
  const item = sep > 0 ? text.slice(sep + 1).trim() : "";
  if (!key) return false;
  if (item) return true;
  if (sep > 0 || key === "events" || key === "other") return false;
  const entry = options.find((o) => o.value === key);
  return !!entry && (entry.items?.length ?? 0) === 0;
}

export function setSharedChannelOptions(options: ChannelOption[]) {
  publish(options);
}

/** Visible channels in dropdown order, plus a label lookup for any stored key. */
export function useChannelOptions(): { options: ChannelOption[]; labelFor: (key: string) => string } {
  const [options, setOptions] = useState<ChannelOption[]>(cache ?? DEFAULT_OPTIONS);
  useEffect(() => {
    listeners.add(setOptions);
    if (cache) setOptions(cache);
    else void load();
    return () => { listeners.delete(setOptions); };
  }, []);
  const labelFor = useMemo(() => {
    const map = new Map<string, string>(Object.entries(MARKETING_SOURCE_LABELS));
    options.forEach((o) => map.set(o.value, o.label));
    return (key: string) => map.get(key) ?? key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }, [options]);
  return { options, labelFor };
}
