import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { preferRebuilt } from "@/app/shell/nav";
import type { InboxItem } from "@/shared/api/generated/model";
import { finishItem, readItem, restoreItem, snoozeItem } from "@/shared/api/generated/inbox/inbox";
import { isApiError } from "@/shared/api/http";
import { notifications } from "@/shared/api/legacy";
import { toast } from "@/shared/ui";

/** What the inbox and the bell do with an item: open it, finish it, bring it back, snooze it, or accept its suggestion. */
export function useInboxActions(after?: () => void) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["/api/v2/inbox"] });
    void queryClient.invalidateQueries({ queryKey: ["/api/v2/inbox/counts"] });
    // My day lists Needs action too.
    void queryClient.invalidateQueries({ queryKey: ["/api/v2/my-day"] });
  };
  const onError = (error: unknown) => toast.error(isApiError(error) ? error.message : "Couldn't update that");
  const done = useMutation({ mutationFn: (id: string) => finishItem(id), onSettled: refresh, onError });
  const restore = useMutation({ mutationFn: (id: string) => restoreItem(id), onSettled: refresh, onError });
  const snooze = useMutation({
    mutationFn: ({ id, until }: { id: string; until: Date }) => snoozeItem(id, { until: until.toISOString() }),
    onSuccess: (_, { until }) => toast.success(`Snoozed until ${until.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}`),
    onSettled: refresh,
    onError,
  });
  const accept = useMutation({
    mutationFn: (id: string) => notifications.accept(id),
    onSuccess: (result) => {
      if (result.deal_id) {
        after?.();
        navigate(preferRebuilt(`/pipeline?deal=${result.deal_id}`));
      }
    },
    onSettled: refresh,
    onError,
  });
  const open = (item: InboxItem) => {
    if (!item.read) void readItem(item.id).then(refresh);
    if (item.link) {
      after?.();
      navigate(preferRebuilt(item.link));
    }
  };
  return { done, restore, snooze, accept, open };
}
