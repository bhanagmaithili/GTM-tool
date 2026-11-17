import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getListContentSequencesQueryKey } from "@/shared/api/generated/content/content";
import { apiFetch } from "@/shared/api/http";

// TODO(Build): replace with the generated hooks once the OpenAPI client is regenerated (list_content_templates, create_content_sequence_from_template).
export interface ContentTemplateStep {
  kind: string;
  label: string;
  offset_days: number;
}

export interface ContentTemplateItem {
  key: string;
  title: string;
  channel: string;
  piece_kind: string;
  rhythm: string;
  interval_days: number | null;
  steps: ContentTemplateStep[];
  note?: string | null;
  approver_ready: boolean;
  /** The plan's own channel names this template matches (empty when the plan has no list or no match). */
  plan_channels?: string[];
}

const BASE = "/api/v2/content-sequence-templates";

export const useContentTemplates = () => useQuery({ queryKey: ["content-sequence-templates"], queryFn: () => apiFetch<ContentTemplateItem[]>(BASE), staleTime: 60_000 });

export function useCreateFromTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (args: { key: string; channel: string; program: string | null; start_date: string }) =>
      apiFetch<{ id: string; piece_kind?: string; channel?: string | null }>(`${BASE}/${args.key}/create`, { method: "POST", body: JSON.stringify({ channel: args.channel, program: args.program, start_date: args.start_date }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: getListContentSequencesQueryKey() }),
  });
}
