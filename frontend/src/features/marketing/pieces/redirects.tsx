import { Navigate, useLocation } from "react-router-dom";

/** The addresses that moved into the two Content pages. Each is only a redirect (bells, emails, bookmarks and My day links made before the move), and each keeps what the address carried. */

/** /marketing/content/pieces -> /marketing/pieces, keeping ?tab= and ?piece=. */
export function ContentPiecesRedirect() {
  const { search } = useLocation();
  return <Navigate replace to={`/marketing/pieces${search}`} />;
}

/** /marketing/publish -> the Ready to publish tab, keeping ?piece= (its drawer opens). */
export function PublishRedirect() {
  const piece = new URLSearchParams(useLocation().search).get("piece");
  return <Navigate replace to={`/marketing/pieces?tab=ready${piece ? `&piece=${encodeURIComponent(piece)}` : ""}`} />;
}

/** /marketing/content/research -> the Research tab of Research and plan, keeping ?slot=. */
export function ResearchRedirect() {
  const slot = new URLSearchParams(useLocation().search).get("slot");
  return <Navigate replace to={`/marketing/content/plan?tab=research${slot ? `&slot=${encodeURIComponent(slot)}` : ""}`} />;
}
