import { useQueryClient } from "@tanstack/react-query";

import type { Inbox } from "@/shared/api/generated/model";
import { adminHere } from "@/shared/session/marketing";
import { useMe } from "@/shared/session/me";

/**
 * Who can do what in the lead inbox. The server says whether you work it (accept, reject, import): the approvers named in
 * Settings → Lead routing and anyone given "Approve inbound leads". Adding a lead to a marketing account, or creating one,
 * is a write for admins and the marketing role (its admin-level rights in Marketing Inbound); senders' keys stay with admins.
 */
export function useInboxAccess(inbox: Inbox | undefined) {
  const { data: me } = useMe();
  return { admin: Boolean(me && !me.impersonated_by && me.is_admin), addsMarketingLeads: adminHere(me, true), triage: Boolean(inbox?.can_approve) };
}

/** After a decision or an import: the inbox, its counts and marketing's numbers. */
export function useRefreshInbox() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ predicate: (query) => /^\/api\/v2\/(intake|marketing)/.test(String(query.queryKey[0])) });
}
