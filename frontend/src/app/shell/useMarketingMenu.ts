import { useMyMenu } from "@/shared/api/generated/content-plan/content-plan";

/** Which Marketing menu groups this person sees (read only). null until it arrives or when the call is refused: they keep today's menu. Asked only in the Marketing workspace. */
export function useMarketingMenu(workspace: string) {
  const query = useMyMenu({ query: { enabled: workspace === "marketing", staleTime: 5 * 60_000, retry: false } });
  return workspace === "marketing" ? (query.data ?? null) : null;
}
