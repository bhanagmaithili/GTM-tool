import { useState } from "react";

import { useGetLeadRouting } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import type { acceptPath } from "./leads";

export type Where = "" | "us" | "outside_us";
const US_NAMES = new Set(["united states", "united states of america", "usa", "us"]);

/** A first guess at where a new company is based, from what the form said; the approver confirms it. */
export function guessWhere(country: string | null | undefined): Where {
  const value = (country ?? "").trim().toLowerCase();
  return !value ? "" : US_NAMES.has(value) ? "us" : "outside_us";
}

export interface RoutingChoice {
  assigneeId: string | null;
  role: "sdr" | "ae";
  reason: "works_account" | "works_prospects" | "rotation" | "chosen";
  territory: "us" | "outside_us" | null;
  /** The new prospect gets this owner from the account already, so nothing needs assigning. */
  inherited: boolean;
  /** Nobody works the account yet, so its owner slot is set as well as the prospect's. */
  ownsAccount: boolean;
}

/** Who a lead goes to: the server's suggestion (whoever works the account, else the rotation), which the approver may change. */
export function useLeadRouting(lead: InboundLead, path: ReturnType<typeof acceptPath>) {
  const [where, setWhere] = useState<Where>(() => guessWhere(lead.country));
  const [picked, setPicked] = useState<string | null>(null);
  const country = path === "new" ? (where === "us" ? "United States" : where === "outside_us" ? "Outside the US" : undefined) : undefined;
  const suggestion = useGetLeadRouting(lead.id, country ? { country } : undefined, { query: { enabled: path !== "existing", staleTime: 30_000 } });
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } });
  const s = suggestion.data;
  const suggested = s?.assignee?.id ?? null;
  const assigneeId = picked ?? suggested;
  const member = (team.data ?? []).find((person) => person.id === assigneeId);
  const nobodyWorksIt = !s || !["works_account"].includes(s.reason);
  const choice: RoutingChoice = {
    assigneeId,
    role: member?.role === "ae" || (!picked && s?.role === "ae") ? "ae" : "sdr",
    reason: picked && picked !== suggested ? "chosen" : s && s.reason !== "needs_location" && s.reason !== "no_rotation" ? s.reason : "chosen",
    territory: s?.territory ?? null,
    inherited: Boolean(s?.reason === "works_account" && (!picked || picked === suggested)),
    ownsAccount: path === "new" || nobodyWorksIt,
  };
  const people = (team.data ?? []).filter((person) => person.role === "sdr" || person.role === "ae");
  return { where, setWhere, suggestion, choice, people, picked, pick: setPicked };
}
