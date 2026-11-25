import { ROLE_INFO } from "./team/roles";
import { USES } from "./pipeline/uses";
import type { SettingsIndexEntry } from "./settingsIndex.generated";

/** Settings the pages draw from lists kept in code, so the search reads those lists and cannot fall behind them. */
export const STATIC_SETTINGS: SettingsIndexEntry[] = [
  // Each stage's own settings: the stages card shows them, so a search scrolls to that card.
  ...USES.map((use): SettingsIndexEntry => ({ section: "pipeline", kind: "row", title: use.title, card: "Deal stages", anchor: "deal-stages", help: use.text })),
  // The two weekly report cards take their name from a table keyed by the report, which the index builder doesn't read.
  { section: "reports", kind: "card", title: "Weekly CRM digest", anchor: "weekly-crm-digest", help: "Last week's stage moves, account status changes, do-not-contact prospects and imports, in one email." },
  { section: "reports", kind: "card", title: "Team activity report", anchor: "team-activity-report", help: "Each rep's calls, emails and LinkedIn touches for last week." },
  // The roles a member can have: the Team page shows them in each person's role choice.
  ...Object.values(ROLE_INFO).map((role): SettingsIndexEntry => ({ section: "team", kind: "row", title: role.label, card: "Roles", help: role.does, inside: true })),
];
