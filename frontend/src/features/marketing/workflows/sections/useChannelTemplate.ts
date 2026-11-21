import { useQueryClient } from "@tanstack/react-query";

import { getWorkflowTemplateQueryKey, useWorkflowAgentMode, useWorkflowApproveTemplate, useWorkflowSaveTemplate, useWorkflowTemplate, getWorkflowChannelQueryKey, getWorkflowChannelsQueryKey } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import type { ChannelTemplate } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";

export const problem = (e: unknown) => (isApiError(e) ? e.message : "It didn't save. Try again.");

/** The channel's template: what is saved (or the type's defaults), a save that sends the WHOLE template with one part changed, and the sign-off. Shared by the three setup sections. Starts nothing. */
export function useChannelTemplate(channelId: string) {
  const query = useWorkflowTemplate(channelId);
  const queryClient = useQueryClient();
  const saveMutation = useWorkflowSaveTemplate();
  const approveMutation = useWorkflowApproveTemplate();
  const agentMutation = useWorkflowAgentMode();
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: getWorkflowTemplateQueryKey(channelId) });
    void queryClient.invalidateQueries({ queryKey: getWorkflowChannelQueryKey(channelId) });
    void queryClient.invalidateQueries({ queryKey: getWorkflowChannelsQueryKey() });
  };
  const save = (patch: Partial<ChannelTemplate>, handlers: { onSuccess?: () => void; onError?: (message: string) => void } = {}) => {
    if (!query.data) return;
    saveMutation.mutate({ channelId, data: { ...query.data.template, ...patch } }, { onSuccess: () => { refresh(); handlers.onSuccess?.(); }, onError: (e) => handlers.onError?.(problem(e)) });
  };
  const approve = (approved: boolean, handlers: { onSuccess?: () => void; onError?: (message: string) => void } = {}) =>
    approveMutation.mutate({ channelId, data: { approved } }, { onSuccess: () => { refresh(); handlers.onSuccess?.(); }, onError: (e) => handlers.onError?.(problem(e)) });
  /** The admin switch: test (the stub) or live agents. A refused switch answers its plain reason and changes nothing. */
  const setAgentMode = (mode: "test" | "live", handlers: { onSuccess?: () => void; onError?: (message: string) => void } = {}) =>
    agentMutation.mutate({ channelId, data: { mode } }, { onSuccess: () => { refresh(); handlers.onSuccess?.(); }, onError: (e) => handlers.onError?.(problem(e)) });
  return { query, view: query.data, setAgentMode, switching: agentMutation.isPending, save, saving: saveMutation.isPending, approve, approving: approveMutation.isPending };
}
