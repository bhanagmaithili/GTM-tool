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

/** /marketing/events/<id>: that event's page, which is shared with every workspace. */
export function EventRedirect() {
  const { id = "" } = useParams();
  return <Navigate to={`/events/${id}`} replace />;
}

/** /meetings/manage and /pre-meeting-assistance: the meetings list (keeping the quick-create "New meeting"). */
export function MeetingsRedirect() {
  const params = new URLSearchParams(useLocation().search);
  return <Navigate to={params.get("new") === "meeting" ? "/meetings?new=meeting" : "/meetings"} replace />;
}

/**
 * /account-sourcing, /companies, /import and /marketing-inbound/accounts: the
 * accounts list, keeping what the old links asked for (add an account by name,
 * import a file, an import's accounts, the marketing view).
 */
export function AccountsRedirect({ origin, importing }: { origin?: "marketing"; importing?: boolean }) {
  const params = new URLSearchParams(useLocation().search);
  const next = new URLSearchParams();
  if (params.get("new") === "company") {
    next.set("new", "account");
    if (params.get("name")) next.set("name", params.get("name") as string);
  }
  if (importing) next.set("import", "1");
  if (params.get("batch")) next.set("batch", params.get("batch") as string);
  if (origin) next.set("origin", origin);
  const query = next.toString();
  return <Navigate to={`/accounts${query ? `?${query}` : ""}`} replace />;
}

/** /account-sourcing/<id> and /companies/<id>: that account's page. */
export function AccountRedirect() {
  const { id = "" } = useParams();
  return <Navigate to={`/accounts/${id}`} replace />;
}
