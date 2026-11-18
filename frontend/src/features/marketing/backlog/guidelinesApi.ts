import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import { useAuth } from "@/shared/session/auth";

/** Writing guidelines (gtm/modules/marketing_backlog/guidelines_api.py): the house style, a guideline per channel, and the admin settings. Plain text; each carries who last edited it and when. */
export interface Guideline {
  text: string;
  edited_by: string | null;
  edited_at: string | null;
  can_edit: boolean;
  max_chars: number;
}
export interface GuidelineSettings {
  on: boolean;
  house_editor_ids: string[];
  house_editor_names: string[];
}
const BASE = "/api/v2/marketing-backlog";
const put = <T>(url: string, data: unknown) => apiFetch<T>(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
const useViewer = () => useAuth().user?.id ?? "anonymous"; // who can edit follows the viewed person, so each person has their own cached answer
const HOUSE = (viewer: string) => ["marketing-backlog", "guidelines", "house", viewer];
const SETTINGS = ["marketing-backlog", "guidelines", "settings"];
const channelKey = (id: string, viewer: string) => ["marketing-backlog", "guidelines", "channel", id, viewer];

// Short staleness: who may edit follows the viewed user, so a view-as switch must not show the previous person's answer.
export const useHouseStyle = () => useQuery({ queryKey: HOUSE(useViewer()), queryFn: () => apiFetch<Guideline>(`${BASE}/guidelines/house-style`), staleTime: 10_000, refetchOnWindowFocus: true });
export const useChannelGuidelines = (channelId: string) => useQuery({ queryKey: channelKey(channelId, useViewer()), queryFn: () => apiFetch<Guideline>(`${BASE}/channels/${channelId}/guidelines`), staleTime: 10_000, refetchOnWindowFocus: true });
export const useGuidelineSettings = (enabled: boolean) => useQuery({ queryKey: SETTINGS, queryFn: () => apiFetch<GuidelineSettings>(`${BASE}/guidelines-settings`), enabled, staleTime: 10_000 });

export function useSaveHouseStyle() {
  const client = useQueryClient();
  const viewer = useViewer();
  return useMutation({ mutationFn: (text: string) => put<Guideline>(`${BASE}/guidelines/house-style`, { text }), onSuccess: (data) => client.setQueryData(HOUSE(viewer), data) });
}
export function useSaveChannelGuidelines(channelId: string) {
  const client = useQueryClient();
  const viewer = useViewer();
  return useMutation({ mutationFn: (text: string) => put<Guideline>(`${BASE}/channels/${channelId}/guidelines`, { text }), onSuccess: (data) => client.setQueryData(channelKey(channelId, viewer), data) });
}
export function useSaveGuidelineSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: { on?: boolean; house_editor_ids?: string[] }) => put<GuidelineSettings>(`${BASE}/guidelines-settings`, data),
    onSuccess: (data) => client.setQueryData(SETTINGS, data),
  });
}
