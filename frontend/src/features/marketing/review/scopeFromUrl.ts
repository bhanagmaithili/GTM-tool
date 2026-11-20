import type { ListContentPiecesScope } from "@/shared/api/generated/model";

const SCOPES: ListContentPiecesScope[] = ["mine", "approving", "ready", "authored", "all"];
const TAB_NAMES: Record<string, ListContentPiecesScope> = { waiting_on_me: "mine", to_approve: "approving", ready_to_make_live: "ready", my_drafts: "authored", all: "all" };

/** The tab a link asks for: ?scope=approving (the form My day uses) or ?tab=to_approve (the queue's own name) open the same tab. Anything else: Waiting on me. */
export function scopeFromUrl(params: URLSearchParams): ListContentPiecesScope {
  const scope = params.get("scope") as ListContentPiecesScope | null;
  if (scope && SCOPES.includes(scope)) return scope;
  return TAB_NAMES[params.get("tab") ?? ""] ?? "mine";
}
