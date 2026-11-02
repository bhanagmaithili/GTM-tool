import { formatDay } from "@/shared/lib/format";

export interface NoteSection {
  key: string;
  label: string;
  points: string[];
}

const PARTS: [string, string][] = [["stands", "Where it stands"], ["blocking", "What's blocking it"], ["warm", "How to keep it warm"], ["engage", "Who else to engage"]];
export const NEXT_ACTION_LABEL = "Next best action";
// The agent writes its note as one block of lines, and nearly always ends it with this. Everything after the label is the action.
const NEXT_ACTION = /(^|[.!?]\s+)(?:single\s+)?next(?:\s+best)?\s+action\s*:\s*(.+)$/i;
const LIST_MARK = /^\s*(?:[-•*]|\d+[.)])\s+/;
const SHORTENED = /(?:^|\s)(?:e\.g|i\.e|vs|etc|inc|ltd|corp|co|dr|mr|mrs|ms|st|no|[A-Z])\.$/i;
const ISO_DAY = /\b20\d{2}-\d{2}-\d{2}\b/g;

function sentences(line: string): string[] {
  const pieces = line.replace(/([.!?])\s+(?=[A-Z0-9"“(])/g, "$1\n").split("\n");
  return pieces.reduce<string[]>((out, piece) => {
    const before = out[out.length - 1];
    if (before !== undefined && SHORTENED.test(before)) out[out.length - 1] = `${before} ${piece}`;
    else out.push(piece);
    return out;
  }, []);
}

const capitalised = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);

/** The workspace's name for each stage, and a day people read, where the agent wrote `demo_done` and 2026-11-02. */
function readable(value: string, stages: { id: string; label: string }[]): string {
  const named = stages.reduce((out, stage) => out.replace(new RegExp(`\\b${stage.id}\\b`, "g"), stage.label), value);
  return named.replace(ISO_DAY, (day) => formatDay(day));
}

function lines(value: unknown): string[] {
  if (typeof value === "string") return value.split(/\n+/);
  if (Array.isArray(value)) return value.map(String);
  return value ? [JSON.stringify(value)] : [];
}

/** The deal note as short points, one thought each, with its next action on its own. */
export function noteSections(note: Record<string, unknown> | null | undefined, stages: { id: string; label: string }[] = []): { sections: NoteSection[]; nextAction: string | null } {
  let nextAction = lines(note?.next_action ?? note?.next_best_action).join(" ").trim() || null;
  const sections = PARTS.map(([key, label]) => {
    const points = lines(note?.[key]).flatMap((raw) => {
      const line = raw.replace(LIST_MARK, "").trim();
      const action = NEXT_ACTION.exec(line);
      if (!action) return sentences(line);
      nextAction ??= action[2].trim();
      return sentences(line.slice(0, action.index + action[1].trimEnd().length));
    });
    return { key, label, points: points.map((point) => readable(point.trim(), stages)).filter(Boolean) };
  }).filter((section) => section.points.length);
  return { sections, nextAction: nextAction ? capitalised(readable(nextAction, stages)) : null };
}
