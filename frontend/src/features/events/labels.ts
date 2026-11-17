export const TYPE_LABELS: Record<string, string> = { tradeshow: "Tradeshow", roundtable: "Roundtable", webinar: "Webinar" };
/** Suggestions for the optional format label on an event (free text is allowed): a roundtable may be a fireside chat or a dinner. It never changes the type. */
export const FORMAT_SUGGESTIONS = ["Roundtable", "Fireside chat", "Dinner"] as const;
/** The words shown for a stage on this event's type; the stage name itself is unchanged. */
export const stageLabel = (labels: Record<string, string> | undefined, stage: string): string => labels?.[stage] ?? stage;
export const APPROVAL_LABELS: Record<string, string> = { qualification: "Qualification", commercial: "Commercial", finance: "Finance", expense: "Small request" };
export const ITEM_STATUS_LABELS: Record<string, string> = { pending: "To do", done: "Done", covered_by_package: "Covered by package", to_buy: "To buy", to_ship: "To ship", not_needed: "Not needed" };
export const DECISION_LABELS: Record<string, string> = { approve: "Approve", reject: "Reject", more_info: "Ask for more information", go: "Go", go_with_changes: "Go with changes", no_go: "No go", comment: "Comment" };
export const DOC_KIND_LABELS: Record<string, string> = { quote: "Quote", agreement: "Agreement", insurance: "Insurance", manual: "Manual", floorplan: "Floor plan", order: "Order" };
/** A qualification is the shortlist decision: its answers read Go, Go small and Skip (stored as go, go_with_changes and no_go). Every other request keeps the usual words. */
const QUALIFICATION_WORDS: Record<string, string> = { go: "Go", go_with_changes: "Go small", no_go: "Skip" };
export const decisionLabel = (kind: string, decision: string): string => (kind === "qualification" ? QUALIFICATION_WORDS[decision] : undefined) ?? DECISION_LABELS[decision] ?? decision;
export const NEEDS_REASON = new Set(["reject", "no_go", "more_info", "go_with_changes"]);
/** A qualification (the shortlist Go) is kept with who, when and why: a yes needs the reason too. */
export const needsReason = (kind: string, decision: string) => NEEDS_REASON.has(decision) || (kind === "qualification" && (decision === "go" || decision === "approve"));

export function money(cents: number | null | undefined, currency: string): string {
  if (cents == null) return "";
  return new Intl.NumberFormat("en", { style: "currency", currency, maximumFractionDigits: 0 }).format(cents / 100);
}

/** Major units text to cents; null when the box is empty, undefined when it isn't a number. */
export function toCents(text: string): number | null | undefined {
  const clean = text.replace(/[, ]/g, "").trim();
  if (!clean) return null;
  const value = Number(clean);
  return Number.isFinite(value) && value >= 0 ? Math.round(value * 100) : undefined;
}
export const STAGES = ["Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done"] as const;
/** The words an approver may answer a request with: a small request takes approve, reject or more information; a gate takes go, go with changes, no go or more information. */
export const decisionsFor = (kind: string): string[] => (kind === "expense" ? ["approve", "reject", "more_info"] : ["go", "go_with_changes", "no_go", "more_info"]);
export const STATUS_TONES: Record<string, "neutral" | "success" | "danger" | "warning" | "info"> = { waiting: "info", more_info: "warning", approved: "success", rejected: "danger", withdrawn: "neutral" };
