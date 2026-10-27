import type { Card, PageContext } from "@/shared/api/generated/model";

/** What the server streams while Zippy answers. */
export type ZippyEvent =
  | { type: "start" }
  | { type: "thinking"; label: string }
  | { type: "step"; label: string; error?: boolean }
  | { type: "text"; delta: string }
  | { type: "card"; card: Card }
  | { type: "done"; message: unknown };

/** The answer being written right now, before it's stored. */
export interface LiveTurn {
  question: string;
  playbook: string | null;
  text: string;
  steps: { label: string; error?: boolean }[];
  doing: string | null;
  cards: Card[];
  error: string | null;
}

export interface Ask {
  text?: string;
  /** A starter's key; its question is asked when there's no text. */
  playbook?: string;
  /** The label shown for a starter while it runs. */
  label?: string;
  /** The question as the person sees it (a starter's full question). */
  shown?: string;
  page?: PageContext | null;
  /** Start a new conversation instead of continuing the open one. */
  fresh?: boolean;
}
