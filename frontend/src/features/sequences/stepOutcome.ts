// Older LinkedIn steps named the kind of touch; logging one starts from that outcome.
const LINKEDIN_OUTCOME: Record<string, string> = { dm: "sent", follow_up: "follow_up", inmail: "inmail" };

export const linkedinOutcome = (category: string | null | undefined) => LINKEDIN_OUTCOME[category ?? ""];
