import { useState } from "react";

import type { ToneReadResult } from "@/shared/api/generated/model";
import { readMessageTone } from "@/shared/api/generated/outreach/outreach";

const DIDNT_RUN: ToneReadResult = { ran: false, flags: [], note: "The tone read didn't run: it took too long. The rules above still ran." };
// The server stops waiting first. This is for when the server can't be reached at all.
const LONGEST_WAIT_MS = 4000;

export interface ToneGate {
  reading: boolean;
  /** What the read found on exactly these words, for the box to show. */
  shown: (words: string) => ToneReadResult | null;
  /** They've seen what it found on these words, so the next press goes. */
  anyway: (words: string) => boolean;
  /** When they press Send. It says whether to go on: it holds once, to show what it found, and never again on the same words. */
  pass: (words: string) => Promise<{ go: boolean; didntRun: boolean }>;
}

/** The AI's read of how a person's own words sound, when they press Send and never as they type. It can't stop a send, and it won't keep them long. */
export function useToneGate(channel: string, prospectId: string | null | undefined, ask?: () => Promise<ToneReadResult>): ToneGate {
  const [seen, setSeen] = useState<{ words: string; read: ToneReadResult } | null>(null);
  const [reading, setReading] = useState(false);
  const anyway = (words: string) => seen?.words === words && Boolean(seen.read.flags?.length);
  const pass = async (words: string) => {
    if (anyway(words)) return { go: true, didntRun: false };
    setReading(true);
    const asking = (ask ? ask() : readMessageTone({ body: words, channel, prospect_id: prospectId ?? null })).catch(() => DIDNT_RUN);
    const read = await Promise.race([asking, new Promise<ToneReadResult>((resolve) => window.setTimeout(() => resolve(DIDNT_RUN), LONGEST_WAIT_MS))]);
    setReading(false);
    setSeen({ words, read });
    return { go: !read.flags?.length, didntRun: !read.ran };
  };
  return { reading, pass, anyway, shown: (words) => (seen?.words === words ? seen.read : null) };
}
