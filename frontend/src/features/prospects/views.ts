import type { AccountsPersona } from "@/features/accounts/persona";
import type { ProspectListState } from "./useProspectListState";

export type ViewId = "mine" | "never_called" | "another_channel" | "followups" | "waiting_review" | "everyone" | "at_deals" | "buyers" | "may_have_left" | "no_owner" | "needs_data" | "all" | "meetings" | "marketing" | "marketing_all" | "ceos";

export interface View {
  id: ViewId;
  label: string;
  patch: Partial<ProspectListState>;
  hideWhenZero?: boolean;
}

// What a view decides. Everything else (search, a status picked by hand) is the person's.
const OWNED = { mine: false, sort: "recent", calls: "", followup: "", assigned: "", role: [], prospect_status: [], email: [], phone: "", owner: [], account_status: [], origin: "", meetings: false, needs_data: false, campaign: "", open_deal: false, ceo: false } satisfies Partial<ProspectListState>;

const WAITING: View = { id: "waiting_review", label: "Waiting for review", patch: { prospect_status: ["pending_review"] } };
const NO_OWNER: View = { id: "no_owner", label: "No owner", patch: { owner: ["__unassigned__"] } };
const EVERYONE: View = { id: "everyone", label: "Everyone's", patch: {} };
// CEOs have their own view, and nothing adds them to a campaign by itself (prospects/ceo.py on the server).
const CEOS: View = { id: "ceos", label: "CEOs", patch: { ceo: true, sort: "touched" } };
const MY_CEOS: View = { ...CEOS, patch: { ...CEOS.patch, mine: true } };

const REVIEWER: View[] = [
  WAITING,
  { id: "may_have_left", label: "May have left", patch: { email: ["elsewhere"] }, hideWhenZero: true },
  { id: "needs_data", label: "Needs data", patch: { needs_data: true }, hideWhenZero: true },
  NO_OWNER,
  CEOS,
  { id: "all", label: "All", patch: {} },
];

export function viewsFor(persona: AccountsPersona, reviewer: boolean): View[] {
  if (reviewer) return REVIEWER;
  switch (persona) {
    case "ae":
      return [
        { id: "mine", label: "Mine", patch: { mine: true, sort: "touched" } },
        { id: "at_deals", label: "At my deals", patch: { mine: true, open_deal: true, sort: "touched" } },
        { id: "buyers", label: "Buyers & champions", patch: { mine: true, role: ["economic_buyer", "champion"], sort: "touched" } },
        { id: "never_called", label: "Never called", patch: { mine: true, calls: "never", sort: "touched_asc" } },
        MY_CEOS,
        { ...WAITING, patch: { ...WAITING.patch, mine: true }, hideWhenZero: true },
        EVERYONE,
      ];
    case "lead":
      return [
        { id: "all", label: "All", patch: { sort: "touched" } },
        { id: "meetings", label: "Meetings", patch: { meetings: true, sort: "touched" } },
        WAITING,
        NO_OWNER,
        CEOS,
      ];
    case "marketing":
      return [
        { id: "marketing", label: "Marketing leads", patch: { origin: "marketing" } },
        { id: "marketing_all", label: "All", patch: { origin: "all" } },
      ];
    default:
      return [
        { id: "mine", label: "Mine", patch: { mine: true, sort: "touched_asc" } },
        { id: "never_called", label: "Never called", patch: { mine: true, calls: "never", phone: "has", sort: "touched_asc" } },
        { id: "another_channel", label: "Try another channel", patch: { mine: true, calls: "3plus", sort: "touched_asc" } },
        { id: "followups", label: "Follow-ups", patch: { mine: true, followup: "week", sort: "followup" }, hideWhenZero: true },
        MY_CEOS,
        { ...WAITING, patch: { ...WAITING.patch, mine: true }, hideWhenZero: true },
        EVERYONE,
      ];
  }
}

/** The state a view means: its own filters and sort, keeping the search and anything else picked by hand. */
export function applyView(state: ProspectListState, view: Pick<View, "patch"> & { id: string }): ProspectListState {
  return { ...state, ...OWNED, ...view.patch, view: view.id, page: 0 } as ProspectListState;
}

/** Filters added on top of the view, so "Reset view" can say so. */
export function isEdited(state: ProspectListState, view: View | undefined): boolean {
  if (!view) return false;
  const clean = applyView({ ...state, status: [], call: [], linkedin: [], event: [], channel: [], zone: [], working_now: false, sequence: [], ae: [], sdr: [], q: "" }, view);
  const keys = ["status", "call", "linkedin", "event", "channel", "zone", "sequence", "ae", "sdr", "role", "prospect_status", "email", "account_status", "owner"] as const;
  return Boolean(state.q) || keys.some((key) => state[key].join() !== clean[key].join()) || state.phone !== clean.phone || state.calls !== clean.calls || state.followup !== clean.followup || state.origin !== clean.origin || state.needs_data !== clean.needs_data || state.working_now !== clean.working_now || state.open_deal !== clean.open_deal || state.ceo !== clean.ceo;
}
