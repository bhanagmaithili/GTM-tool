export type PrimaryAction = { kind: "assign" } | { kind: "open_deal"; dealId: string } | { kind: "sequence" } | { kind: "note" };

/** The one main button on "Where it stands". */
export function primaryAction(input: { canAssign: boolean; unowned: boolean; openDeal?: { id: string }; prospects: number; anyInSequence: boolean; isOwner: boolean; canEdit: boolean; customer?: boolean }): PrimaryAction | null {
  if (input.canAssign && input.unowned) return { kind: "assign" };
  if (input.openDeal) return { kind: "open_deal", dealId: input.openDeal.id };
  // A customer is never nudged into a campaign; a rep can still add them from the menu.
  if (input.canEdit && input.isOwner && input.prospects > 0 && !input.anyInSequence && !input.customer) return { kind: "sequence" };
  if (input.canEdit) return { kind: "note" };
  return null;
}

function words(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

/** What to do next, and who said so. Never invents text: the deal assistant's note, the deal's own next step, then the Intent 1 alert. */
export function nextLine(input: { note?: Record<string, unknown> | null; dealNextStep?: string | null; alertNextStep?: string | null }): { text: string; by: "Deal assistant" | "Deal" | "Intent 1" } | null {
  const fromNote = words(input.note?.next_action);
  if (fromNote) return { text: fromNote, by: "Deal assistant" };
  const fromDeal = words(input.dealNextStep);
  if (fromDeal) return { text: fromDeal, by: "Deal" };
  const fromAlert = words(input.alertNextStep);
  if (fromAlert) return { text: fromAlert, by: "Intent 1" };
  return null;
}
