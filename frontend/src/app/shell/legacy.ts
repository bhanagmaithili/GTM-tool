/**
 * The seam between the new shell and the classic modules it still wraps: the
 * session (sign-out, view-as) and the live deal-board
 * stream (which the classic boards share). This is the only file
 * under src/app allowed to import classic code (see eslint.config.js); each
 * export goes away when its module is rebuilt.
 */
export { AuthProvider, useAuth } from "@/lib/AuthContext";
export { getCachedUsers } from "@/lib/cachedFetch";
export { useBoardStream } from "@/hooks/useBoardStream";
