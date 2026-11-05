import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { NotesDialog } from "@/features/dealcycle/NotesDialog";
import { useInboxActions } from "@/features/inbox/useInboxActions";
import { useAlertActions } from "@/features/intent/useAlertActions";
import { useChannelLabel } from "@/features/marketing/useChannels";
import { useMeetingActions } from "@/features/meetings/useMeetingActions";
import { useReach } from "@/features/reach/reach";
import { ReviewEmailDialog } from "@/features/sequences/ReviewEmailDialog";
import { useTaskActions, useRefreshTasks } from "@/features/tasks/useTaskActions";
import { useTaskWork } from "@/features/tasks/useTaskWork";
import { askDealUpdate, getGetDayReviewQueryKey, getGetMyDealCycleQueryKey } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { useGetMeetingOptions } from "@/shared/api/generated/meetings/meetings";
import type { AlertView, CloseDate, Meeting, TaskItem } from "@/shared/api/generated/model";
import { getGetMyDayCountQueryKey, getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import { isApiError } from "@/shared/api/http";
import { notifications, updateDeal } from "@/shared/api/legacy";
import { setFollowUp, setTaskStatus, updateTask } from "@/shared/api/legacyWork";
import { eachLimited } from "@/shared/lib/eachLimited";
import { Button, Dialog, toast } from "@/shared/ui";
import type { Dial } from "./queue/buildQueue";
import type { RowContext } from "./queue/kinds/shared";
import type { DealRow, QualifyRow } from "./queue/types";
import { BriefSheet } from "./sheets/BriefSheet";
import { IntentSheet } from "./sheets/IntentSheet";
import { MoveDealDialog } from "./sheets/MoveDealDialog";
import { CloseDatesSheet, DealsSheet } from "./sheets/ListSheets";
import { QualifyDialog } from "./sheets/QualifyDialog";

type Open =
  | { window: "notes"; meeting: { id: string; title: string } }
  | { window: "brief"; meeting: Meeting }
  | { window: "qualify"; row: QualifyRow }
  | { window: "intent"; alerts: AlertView[] }
  | { window: "deals"; rows: DealRow[]; title: string }
  | { window: "close"; deals: CloseDate[] }
  | { window: "review"; prospectId: string; taskId: string }
  | { window: "move"; dealId: string; to: string }
  | { window: "all_done"; tasks: TaskItem[] };

interface Options {
  now: Date;
  canAct: boolean;
  morningHour: number;
  onOpenTask: (task: TaskItem) => void;
  onOpenSteps: (tasks: TaskItem[]) => void;
  onSkipCloseDates: () => void;
  onSkipMoveAsk: (meetingId: string) => void;
}

/** Everything a row can do, and the side windows it opens, kept in one place so rows stay plain. */
export function useDayActions({ now, canAct, morningHour, onOpenTask, onOpenSteps, onSkipCloseDates, onSkipMoveAsk }: Options) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const actions = useTaskActions();
  const inbox = useInboxActions();
  const meetingActions = useMeetingActions();
  const work = useTaskWork();
  const reach = useReach();
  const refreshTasks = useRefreshTasks();
  const alertActions = useAlertActions(() => undefined);
  const channelLabel = useChannelLabel();
  const { data: options } = useGetMeetingOptions({ query: { staleTime: 5 * 60_000 } });
  const [open, setOpen] = useState<Open | null>(null);
  const [queue, setQueue] = useState<Dial[]>([]);

  const refreshDay = () => {
    for (const key of [getGetMyDayQueryKey(), getGetMyDayCountQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const dial = (target: Dial, list: Dial[]) => {
    setQueue(list);
    work.setCall({ prospectId: target.prospectId, phone: target.phone, cadenceTaskId: target.cadenceTaskId, dialOnOpen: true });
  };
  const current = queue.findIndex((entry) => entry.prospectId === work.call?.prospectId);
  const following = current >= 0 ? queue[current + 1] : undefined;

  const snoozeAll = async (tasks: TaskItem[], until: Date) => {
    const { done, failed } = await eachLimited(tasks, 4, (task) => updateTask(task.id, { due_at: until.toISOString() }));
    refreshTasks();
    if (failed) {
      toast.error(`${done} moved, ${failed} didn't`);
      return;
    }
    const when = until.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
    const undo = () => void eachLimited(tasks, 4, (task) => updateTask(task.id, { due_at: task.due_at ?? null })).then(() => refreshTasks());
    toast.success(`${done} moved to ${when}`, { action: { label: "Undo", onClick: undo } });
  };
  const allDone = async (tasks: TaskItem[]) => {
    const progress = toast.loading(`Marking ${tasks.length} done…`);
    const { done, failed } = await eachLimited(tasks, 4, (task) => setTaskStatus(task.id, "completed"));
    toast.dismiss(progress);
    refreshTasks();
    toast[failed ? "error" : "success"](failed ? `${done} marked done, ${failed} didn't` : `${done} marked done`);
  };

  const ctx: RowContext = {
    now,
    canAct,
    morningHour,
    actions,
    inbox,
    meetingActions,
    outcomes: options?.outcomes,
    channelLabel: (channel) => channelLabel(channel) ?? "",
    call: (target) => dial(target, []),
    callAll: (dials) => {
      if (dials.length) dial(dials[0], dials);
    },
    touch: (channel, prospect, taskId, initial) => work.setTouch({ channel, prospect, taskId, initial }),
    email: reach.email,
    openReview: (task) => {
      if (task.prospect) setOpen({ window: "review", prospectId: task.prospect.id, taskId: task.id });
    },
    moveFollowUp: (followUp, at) => {
      const { id, name } = followUp.prospect;
      void setFollowUp(id, at ? at.toISOString() : null)
        .then(() => {
          refreshDay();
          toast.success(at ? `Follow-up with ${name} moved` : `Follow-up with ${name} cleared`, {
            action: { label: "Undo", onClick: () => void setFollowUp(id, followUp.due_at).then(refreshDay) },
          });
        })
        .catch((error: unknown) => toast.error(error instanceof Error ? error.message : "The follow-up didn't move"));
    },
    openTask: onOpenTask,
    openSteps: onOpenSteps,
    openNotes: (meeting) => setOpen({ window: "notes", meeting }),
    openBrief: (meeting) => setOpen({ window: "brief", meeting }),
    openQualify: (row) => setOpen({ window: "qualify", row }),
    openIntent: (alerts) => setOpen({ window: "intent", alerts }),
    openDeals: (rows, title) => setOpen({ window: "deals", rows, title }),
    openCloseDates: (deals) => setOpen({ window: "close", deals }),
    askUpdate: (dealId) => {
      void askDealUpdate(dealId)
        .then(() => {
          toast.success("Asked for an update");
          void queryClient.invalidateQueries({ queryKey: getGetDayReviewQueryKey() });
        })
        .catch((error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't send"));
    },
    resolveAlert: (id) => void alertActions.resolve(id),
    snoozeAlert: (id) => void alertActions.snooze(id),
    acceptSuggestion: (notificationId, hasOpenDeal) => {
      void notifications
        .accept(notificationId)
        .then((result) => {
          refreshDay();
          if (result.deal_id) {
            if (!hasOpenDeal) toast.success("Deal created");
            navigate(`/deals/${result.deal_id}`);
          }
        })
        .catch((error: unknown) => toast.error(error instanceof Error ? error.message : hasOpenDeal ? "The deal didn't open" : "The deal wasn't created"));
    },
    dismissSuggestion: (notificationId) => {
      void notifications
        .dismiss(notificationId)
        .then(refreshDay)
        .catch((error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't work"));
    },
    skipCloseDatesThisWeek: onSkipCloseDates,
    openMove: (dealId, to) => setOpen({ window: "move", dealId, to }),
    skipMoveAsk: onSkipMoveAsk,
    clearCloseDate: (deal) => {
      void updateDeal(deal.id, { close_date: null })
        .then(() => {
          toast.success("Close date cleared", { description: deal.name });
          refreshDay();
        })
        .catch((error: unknown) => toast.error(error instanceof Error ? error.message : "The close date didn't save"));
    },
    completeStep: (taskId) => {
      void setTaskStatus(taskId, "completed")
        .then(() => {
          toast.success("Done", { description: "The next step in their sequence is on its way." });
          refreshTasks();
        })
        .catch((error: unknown) => toast.error(error instanceof Error ? error.message : "It wasn't marked done"));
    },
    allDone: (tasks) => setOpen({ window: "all_done", tasks }),
    snoozeAll: (tasks, until) => void snoozeAll(tasks, until),
  };

  const close = () => setOpen(null);
  const windows = useMemo(() => {
    if (!open) return null;
    if (open.window === "notes") {
      return <NotesDialog meetingId={open.meeting.id} title={open.meeting.title} onClose={close} onDone={() => void queryClient.invalidateQueries({ queryKey: getGetMyDealCycleQueryKey() })} />;
    }
    if (open.window === "brief") return <BriefSheet meeting={open.meeting} now={now} onClose={close} />;
    if (open.window === "qualify") return <QualifyDialog row={open.row} onClose={close} />;
    if (open.window === "intent") return <IntentSheet alerts={open.alerts} canAct={canAct} onClose={close} />;
    if (open.window === "deals") return <DealsSheet rows={open.rows} title={open.title} onClose={close} />;
    if (open.window === "close") return <CloseDatesSheet deals={open.deals} canAct={canAct} onClose={close} />;
    if (open.window === "move") {
      return <MoveDealDialog dealId={open.dealId} to={open.to} onClose={() => { close(); void queryClient.invalidateQueries({ queryKey: getGetMyDealCycleQueryKey() }); }} />;
    }
    if (open.window === "review") {
      return (
        <ReviewEmailDialog
          prospectId={open.prospectId}
          taskId={open.taskId}
          onClose={() => {
            close();
            refreshTasks(open.taskId);
          }}
        />
      );
    }
    return (
      <Dialog
        open
        onOpenChange={(next) => !next && close()}
        title={`Mark all ${open.tasks.length} done?`}
        description="Each follow-up closes as if you'd finished it. This doesn't contact anyone."
        footer={
          <>
            <Button onClick={close}>Cancel</Button>
            <Button
              variant="primary"
              onClick={() => {
                void allDone(open.tasks);
                close();
              }}
            >
              Mark all done
            </Button>
          </>
        }
      >
        <span />
      </Dialog>
    );
    // The windows only need to change when one opens or closes; their contents read fresh data themselves.
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  return { ctx, work, actions, windows, following, setQueue, dial };
}
