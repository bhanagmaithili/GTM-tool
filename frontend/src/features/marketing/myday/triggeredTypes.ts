/** Hand-written mirror of GET /content-myday/items (Phase 1 track G). Field names are exactly the server's. */
export type TriggeredScreen = "piece" | "piece_new" | "plan" | "research";

export interface TriggeredLine {
  key: string;
  kind: "piece" | "slot";
  title: string;
  channel: string;
  channel_id: string;
  step: string;
  due_on: string | null;
  state: string;
  sentence: string | null;
  screen: TriggeredScreen;
  target_id: string;
  is_test?: boolean;
}

export interface TriggeredAnswer {
  lines: TriggeredLine[];
}

/** The ONE place a line's button is mapped to its screen: the piece page, Plan or Research. */
export function triggeredTarget(line: Pick<TriggeredLine, "screen" | "target_id">): string {
  if (line.screen === "piece_new") return `/marketing/pieces/${line.target_id}`;
  if (line.screen === "plan") return `/marketing/content/plan?tab=plan&slot=${line.target_id}`;
  if (line.screen === "research") return `/marketing/content/plan?tab=research&slot=${line.target_id}`;
  return `/marketing/pieces/${line.target_id}`;
}

export const triggeredButton: Record<TriggeredScreen, string> = { piece: "Open the piece", piece_new: "Open the piece", plan: "Open in Plan", research: "Open in Research" };
