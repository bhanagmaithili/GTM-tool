import { Navigate, useLocation } from "react-router-dom";

import { PlanPage } from "./PlanPage";

/** /marketing/content/plan: the Plan page. An older link to the combined page's Research tab (?tab=research[&slot=ID]) lands on the Research page, keeping the slot; ?tab=plan and ?slot= keep working here. */
export default function PlanEntry() {
  const params = new URLSearchParams(useLocation().search);
  if (params.get("tab") === "research") {
    const slot = params.get("slot");
    return <Navigate replace to={`/marketing/content/research${slot ? `?slot=${encodeURIComponent(slot)}` : ""}`} />;
  }
  return <PlanPage />;
}
