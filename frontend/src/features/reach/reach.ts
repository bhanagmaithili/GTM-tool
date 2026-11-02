import { createContext, useContext, useState } from "react";

import type { CallTarget } from "@/features/calls/CallScreen";

/** What LinkedIn takes on a connection request. */
export const CONNECT_LIMIT = 200;

export interface EmailTarget {
  /** Who it's to, when they're in the CRM: their stop rule, their address and their timeline. */
  prospectId?: string | null;
  name?: string | null;
  /** Comma-separated. Left out, it's the prospect's own address. */
  to?: string | null;
  cc?: string | null;
  subject?: string | null;
  body?: string | null;
  /** What they wrote, shown above a reply. */
  said?: string | null;
  dealId?: string | null;
  threadId?: string | null;
  inReplyTo?: string | null;
  reply?: boolean;
  onSent?: () => void;
}

export interface LinkedInTarget {
  prospectId: string;
  name?: string | null;
  dealId?: string | null;
  /** Opened from a sequence step: its words are filled in, and marking it sent completes the step. */
  taskId?: string | null;
  /** The kind of touch the step asks for. */
  initial?: string | null;
}

/** One way to Email, Call or LinkedIn someone, from any page. Each opens the same window; nothing goes until a person presses it. */
export interface Reach {
  email: (target: EmailTarget) => void;
  linkedin: (target: LinkedInTarget) => void;
  call: (target: CallTarget) => void;
}

const nowhere = () => undefined;
export const ReachContext = createContext<Reach>({ email: nowhere, linkedin: nowhere, call: nowhere });

export function useReach(): Reach {
  return useContext(ReachContext);
}

export const replySubject = (subject: string | null | undefined) => (subject && /^re:/i.test(subject.trim()) ? subject : `Re: ${subject ?? ""}`.trim());

/** Closing a window with words in it asks first, so a stray click doesn't lose them. */
export function useCloseGuard(dirty: boolean, onClose: () => void) {
  const [asking, setAsking] = useState(false);
  return { asking, keep: () => setAsking(false), close: () => (dirty ? setAsking(true) : onClose()), discard: onClose };
}

/** Tall enough to read the whole message without scrolling, up to a point. Long lines wrap at about this many characters. */
export function messageRows(text: string | null | undefined, least: number, most = 18): number {
  const lines = (text ?? "").split("\n").reduce((total, line) => total + Math.max(1, Math.ceil(line.length / 85)), 0);
  return Math.min(most, Math.max(least, lines + 1));
}
