import { useGetMe } from "@/shared/api/generated/me/me";

const FIVE_MINUTES = 5 * 60_000;

/** The signed-in user, with role capabilities and feature flags from /api/v2/me. */
export function useMe() {
  return useGetMe({ query: { staleTime: FIVE_MINUTES } });
}

/** Fail-safe: false while loading, on error, or when the flag is off. */
export function useFlag(flag: string): boolean {
  const { data } = useMe();
  return Boolean(data?.flags.includes(flag));
}

/** False for the agency, which sees only its own accounts and prospects and never deals; true while loading. */
export function useInTeam(): boolean {
  return useMe().data?.in_team !== false;
}

/** Fail-safe: false while loading or on error. Admins can do everything. */
export function useCan(capability: string): boolean {
  const { data } = useMe();
  return Boolean(data && (data.is_admin || data.capabilities.includes(capability)));
}
