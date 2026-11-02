import { useEffect, useRef, useState } from "react";

import type { QueueEntry } from "./group";

const FADE_MS = 200;

export type ShownEntry = QueueEntry & { leaving?: boolean };

/** A finished row fades out where it was, rather than the list jumping under the mouse. Only what's gone from the whole queue: switching tabs isn't finishing. */
export function useLeavingRows(shown: QueueEntry[], all: QueueEntry[]): ShownEntry[] {
  const previous = useRef(shown);
  const [leaving, setLeaving] = useState<{ entry: QueueEntry; at: number }[]>([]);
  const current = new Set(all.map((entry) => entry.id));
  const key = all.map((entry) => entry.id).join(",");
  useEffect(() => {
    const gone = previous.current.flatMap((entry, at) => (current.has(entry.id) ? [] : [{ entry, at }]));
    previous.current = shown;
    if (!gone.length) return;
    setLeaving(gone);
    const timer = window.setTimeout(() => setLeaving([]), FADE_MS);
    return () => window.clearTimeout(timer);
    // Only when the queue itself changes.
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const merged: ShownEntry[] = [...shown];
  for (const { entry, at } of leaving) if (!current.has(entry.id)) merged.splice(Math.min(at, merged.length), 0, { ...entry, leaving: true });
  return merged;
}
