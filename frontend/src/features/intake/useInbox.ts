import { useQueryClient } from "@tanstack/react-query";

import { useMe } from "@/shared/session/me";

/**
 * Who can do what in the lead inbox. Deciding what happens to a lead and importing lists is for admins and
 * roles given "CRM import" in Settings → Roles & permissions. Adding a lead to a marketing account, or
 * creating one, is the classic app's admin-only write, so those stay with admins.
 */
export function useInboxAccess() {
  const { data: me } = useMe();
  const real = Boolean(me && !me.impersonated_by);
  const admin = real && Boolean(me?.is_admin);
  return { admin, triage: admin || (real && Boolean(me?.capabilities.includes("approve_leads"))) };
}

/** After a decision or an import: the inbox, its counts and marketing's numbers. */
export function useRefreshInbox() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ predicate: (query) => /^\/api\/v2\/(intake|marketing)/.test(String(query.queryKey[0])) });
}
