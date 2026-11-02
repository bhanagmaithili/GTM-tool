/** Which starting set of accounts a role opens on. Write rights never come from here: they're the server's (access.ts). */
export type AccountsPersona = "sdr" | "ae" | "ops" | "lead" | "marketing";

export function accountsPersona(role: string | null | undefined): AccountsPersona {
  switch (role) {
    case "ae":
      return "ae";
    case "admin":
      return "ops";
    case "sales_head":
    case "ceo":
    case "superadmin":
      return "lead";
    case "marketing":
    case "marketing_head":
      return "marketing";
    default:
      return "sdr";
  }
}

/** Reviewer views for ops, or for anyone reviewing sourcing who isn't a leader. */
export function usesReviewerViews(persona: AccountsPersona, canSales: boolean, canPartner: boolean): boolean {
  return persona === "ops" || (persona !== "lead" && (canSales || canPartner));
}
