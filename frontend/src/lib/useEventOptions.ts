import { useCallback, useEffect, useState } from "react";
import { eventOptionsApi } from "./api/events";
import { EVENT_OPTIONS } from "./dealSources";

// The shared event list is saved server-side and editable by anyone. Every
// dropdown reads it through this hook; one module-level cache means an edit in
// one place updates all the others on screen immediately.
let cache: string[] | null = null;
let inflight: Promise<void> | null = null;
const listeners = new Set<(options: string[]) => void>();

function publish(options: string[]) {
  cache = options;
  listeners.forEach((fn) => fn(options));
}

function load(): Promise<void> {
  if (!inflight) {
    inflight = eventOptionsApi
      .list()
      .then((res) => publish(res.options))
      .catch(() => { /* keep the built-in list */ })
      .finally(() => { inflight = null; });
  }
  return inflight;
}

export function setSharedEventOptions(options: string[]) {
  publish(options);
}

export function useEventOptions(): string[] {
  const [options, setOptions] = useState<string[]>(cache ?? [...EVENT_OPTIONS]);
  useEffect(() => {
    listeners.add(setOptions);
    if (cache) setOptions(cache);
    else void load();
    return () => { listeners.delete(setOptions); };
  }, []);
  return options;
}

export function useReloadEventOptions() {
  return useCallback(() => load(), []);
}
