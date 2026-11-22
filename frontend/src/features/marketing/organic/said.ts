/** What the person is told after pressing a button: a short success line (with a link to what was made) or the API's own refusal text. Never nothing. */
export interface Said { tone: "ok" | "warn"; text: string; to?: string; link?: string }
export const failed = (error: unknown): Said => ({ tone: "warn", text: error instanceof Error && error.message ? error.message : "That didn't go through. Nothing was changed." });
