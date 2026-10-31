const ROLE: Record<string, string> = { economic_buyer: "Economic buyer", champion: "Champion", second_budget: "Second budget", signer: "Signer", adjacent: "Adjacent" };

export function roleLabel(role: string | null | undefined): string | null {
  return role ? (ROLE[role] ?? role) : null;
}
