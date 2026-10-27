import { Navigate, useLocation, useParams } from "react-router-dom";

/*
 * The classic prospect and deal pages are gone. Their URLs live on in emails,
 * notifications, Zippy answers and bookmarks, so each one lands on the
 * rebuilt page for the same record.
 */

/** /pipeline?deal=<id> opens that deal; any other /pipeline link opens the pipeline. */
export function PipelineRedirect() {
  const deal = new URLSearchParams(useLocation().search).get("deal");
  return <Navigate to={deal ? `/deals/${deal}` : "/deals"} replace />;
}

/** /prospecting and /contacts: the prospects list (keeping the quick-create "Add prospect"). */
export function ProspectsRedirect({ origin }: { origin?: "marketing" }) {
  const params = new URLSearchParams(useLocation().search);
  const next = new URLSearchParams();
  if (params.get("new") === "prospect") next.set("new", "prospect");
  if (origin) next.set("origin", origin);
  const query = next.toString();
  return <Navigate to={`/prospects${query ? `?${query}` : ""}`} replace />;
}

/** /contacts/<id> and /account-sourcing/contacts/<id>: that prospect's page. */
export function ProspectRedirect() {
  const { id = "" } = useParams();
  return <Navigate to={`/prospects/${id}`} replace />;
}
