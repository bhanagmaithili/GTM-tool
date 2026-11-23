import type { AccountsPersona } from "./persona";
import type { AccountListState } from "./useAccountListState";

export type ViewId = "mine" | "high_intent" | "quiet" | "never" | "thin" | "everyone" | "no_owner" | "no_sdr" | "no_domain" | "deal_no_owner" | "late" | "all" | "marketing" | "marketing_all";

export interface View {
  id: ViewId;
  label: string;
  patch: Partial<AccountListState>;
  hideWhenZero?: boolean;
}

// What a view decides. Everything else (search, a status picked by hand) is the person's.
const OWNED = { mine: false, sort: "recent", agent_intent: [], touched: "", assigned: "", pmin: "", pmax: "", ae: [], sdr: [], unresolved: "", origin: "", open_deal: "", outreach: "", set_aside: "" } satisfies Partial<AccountListState>;

const MINE: View = { id: "mine", label: "Mine", patch: { mine: true, sort: "intent_desc" } };
const HIGH_MINE: View = { id: "high_intent", label: "High intent", patch: { mine: true, agent_intent: ["high"], sort: "intent_desc" } };
const NEVER_MINE: View = { id: "never", label: "Never touched", patch: { mine: true, touched: "never", sort: "intent_desc" } };
const THIN_MINE: View = { id: "thin", label: "Thin", patch: { mine: true, pmax: "2", sort: "intent_desc" } };
const QUIET_MINE: View = { id: "quiet", label: "Quiet", patch: { mine: true, touched: "quiet", sort: "intent_desc" } };
const LATE_MINE: View = { id: "late", label: "Late", patch: { mine: true, outreach: "late", sort: "late_desc" }, hideWhenZero: true };
const EVERYONE: View = { id: "everyone", label: "Everyone's", patch: {} };
const NO_OWNER: View = { id: "no_owner", label: "No owner", patch: { ae: ["__unassigned__"] } };

const REVIEWER: View[] = [
  NO_OWNER,
  { id: "no_sdr", label: "No SDR", patch: { sdr: ["__unassigned__"] } },
  { id: "deal_no_owner", label: "Deal, no owner", patch: { ae: ["__unassigned__"], open_deal: "true" }, hideWhenZero: true },
  { id: "thin", label: "Thin", patch: { pmax: "2" } },
  { id: "no_domain", label: "No real domain", patch: { unresolved: "true" }, hideWhenZero: true },
  { ...MINE, hideWhenZero: true },
  { id: "all", label: "All", patch: {} },
];

export function viewsFor(persona: AccountsPersona, reviewer: boolean): View[] {
  if (reviewer) return REVIEWER;
  switch (persona) {
    case "ae":
      return [MINE, LATE_MINE, HIGH_MINE, QUIET_MINE, NEVER_MINE, EVERYONE];
    case "lead":
      return [
        { id: "high_intent", label: "High intent", patch: { agent_intent: ["high"], sort: "intent_desc" } },
        { id: "late", label: "Late", patch: { outreach: "late", sort: "late_desc" }, hideWhenZero: true },
        { id: "quiet", label: "Quiet", patch: { touched: "quiet", sort: "intent_desc" } },
        NO_OWNER,
        { id: "all", label: "All", patch: {} },
      ];
    case "marketing":
      return [
        { id: "marketing", label: "Marketing inbound", patch: { origin: "marketing" } },
        { id: "marketing_all", label: "All", patch: { origin: "all" } },
      ];
    default:
      return [MINE, LATE_MINE, HIGH_MINE, NEVER_MINE, THIN_MINE, EVERYONE];
  }
}

/** The state a view means: its own filters and sort, keeping the search and anything else picked by hand. */
export function applyView(state: AccountListState, view: Pick<View, "patch"> & { id: string }): AccountListState {
  return { ...state, ...OWNED, ...view.patch, view: view.id, page: 0 } as AccountListState;
}

/** Filters beyond the view's own, so the page can offer "Reset view". */
export function isEdited(state: AccountListState, view: View | undefined): boolean {
  if (!view) return false;
  const want = applyView(state, view);
  const owned = Object.keys(OWNED) as (keyof typeof OWNED)[];
  const differs = owned.some((key) => JSON.stringify(state[key]) !== JSON.stringify(want[key]));
  const extra = state.status.length + state.tier.length + state.fit.length + state.disposition.length + state.event.length + state.intent.length + state.journey.length + state.hq.length + state.channel.length + state.motion.length + state.abm_tier.length;
  return differs || extra > 0 || Boolean(state.pmin && !view.patch.pmin);
}
