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

/** Permissions nobody has by role, admins included: only someone given one has it (working in Partnerships, spec 46.1). */
export const OPT_IN: readonly string[] = ["partner_workspace"];

/** Admins may do everything except what's opt-in. */
export function canDo(me: { is_admin: boolean; capabilities: string[] } | undefined, capability: string): boolean {
  return Boolean(me && ((me.is_admin && !OPT_IN.includes(capability)) || me.capabilities.includes(capability)));
}

/** Fail-safe: false while loading or on error. Admins can do everything but what's opt-in. */
export function useCan(capability: string): boolean {
  const { data } = useMe();
  return canDo(data, capability);
}
