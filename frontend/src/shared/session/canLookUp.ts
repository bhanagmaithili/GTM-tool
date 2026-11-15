import { useAuth } from "./auth";

/**
 * Re-enrich and Validate email are for admins (Rakesh, 15 Nov), and an admin viewing as a rep keeps them: only admins can view as
 * someone. The server refuses anyone else, so this only decides what to show.
 */
export function useCanLookUp(): boolean {
  const { isAdmin, isImpersonating } = useAuth();
  return isAdmin || isImpersonating;
}
