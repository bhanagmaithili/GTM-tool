import { Navigate, useLocation, useParams } from "react-router-dom";

/*
 * The classic prospect and deal pages are gone. Their URLs live on in emails,
 * notifications, Zippy answers and bookmarks, so each one lands on the
 * rebuilt page for the same record.
 */

/** /pipeline?deal=<id> opens that deal, ?new=deal the New deal form; any other /pipeline link opens the pipeline. */
export function PipelineRedirect() {
  const params = new URLSearchParams(useLocation().search);
  const deal = params.get("deal");
  return <Navigate to={deal ? `/deals/${deal}` : params.get("new") === "deal" ? "/deals?new=deal" : "/deals"} replace />;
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

/** /meetings/manage and /pre-meeting-assistance: the meetings list (keeping the quick-create "New meeting"). */
export function MeetingsRedirect() {
  const params = new URLSearchParams(useLocation().search);
  return <Navigate to={params.get("new") === "meeting" ? "/meetings?new=meeting" : "/meetings"} replace />;
}
