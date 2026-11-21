import type { ReactNode } from "react";

/** One entry of the section rail. `node` is the section's own component: the shell mounts whichever is open and knows nothing about its fields. */
export interface DetailSection {
  id: string;
  label: string;
  node: ReactNode;
}

/** The rail's fixed order, from the field spec. Sections of the channel type that are not named here sit after "Workflow steps", in the order the server sent them; Notifications, New flow and Advanced close the list. */
export const LEAD = ["Summary", "Identity", "Output goal and schedule", "Result goals", "People and approval", "Workflow steps"] as const;
export const TAIL = ["Notifications", "New flow", "Advanced"] as const;

const rank = (label: string, serverOrder: number): number => {
  const lead = (LEAD as readonly string[]).indexOf(label);
  if (lead >= 0) return lead;
  const tail = (TAIL as readonly string[]).indexOf(label);
  if (tail >= 0) return 1000 + tail;
  return 100 + serverOrder;
};

/** Put the sections in rail order. Stable, so two sections of the type's own keep the server's order. */
export function inRailOrder(sections: DetailSection[]): DetailSection[] {
  return sections.map((s, i) => ({ s, r: rank(s.label, i) })).sort((a, b) => a.r - b.r).map((x) => x.s);
}
