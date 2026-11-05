import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { useInboxActions } from "@/features/inbox/useInboxActions";
import type { useMeetingActions } from "@/features/meetings/useMeetingActions";
import type { EmailTarget } from "@/features/reach/reach";
import type { TouchChannel, TouchProspect } from "@/features/sequences/LogTouchDialog";
import { SNOOZES, snoozeTo } from "@/features/tasks/taskDue";
import type { TaskActions } from "@/features/tasks/useTaskActions";
import type { AlertView, CloseDate, FollowUp, Meeting, PicklistOption, TaskItem } from "@/shared/api/generated/model";
import { Button, MenuItem, MenuLabel, type TagColor } from "@/shared/ui";
import type { Dial } from "../buildQueue";
import type { DealRow, QualifyRow, QueueKind } from "../types";

export type Ink = "primary" | "secondary";

export interface RowParts {
  kind: QueueKind;
  mark: ReactNode;
  title: string;
  /** Where the title goes: the record behind the row. */
  href?: string;
  subtitle?: ReactNode;
  tag?: { label: string; color: TagColor };
  agent?: string;
  due?: { label: string; late?: boolean };
  /** Drawn in ink on the focused row only, so there's one main action on the page. */
  primary?: (ink: Ink) => ReactNode;
  /** The times a Snooze beside the main action offers, on rows where moving the work is as likely as doing it. */
  snooze?: ReactNode;
  menu?: ReactNode;
  /** How a screen reader says the row. */
  label: string;
}

/** What rows need from the page: its clock, the existing actions, and the windows it owns. */
export interface RowContext {
  now: Date;
  canAct: boolean;
  morningHour: number;
  actions: TaskActions;
  inbox: ReturnType<typeof useInboxActions>;
  meetingActions: ReturnType<typeof useMeetingActions>;
  outcomes: PicklistOption[] | undefined;
  channelLabel: (channel: string | null | undefined) => string;
  call: (dial: Dial) => void;
  /** Runs the dialler over this list. */
  callAll: (dials: Dial[]) => void;
  touch: (channel: TouchChannel, prospect: TouchProspect, taskId?: string, initial?: string) => void;
  email: (target: EmailTarget) => void;
  /** Read a sequence's email and send it, in place. */
  openReview: (task: TaskItem) => void;
  moveFollowUp: (followUp: FollowUp, at: Date | null) => void;
  openTask: (task: TaskItem) => void;
  openSteps: (tasks: TaskItem[]) => void;
  openNotes: (meeting: { id: string; title: string }) => void;
  openBrief: (meeting: Meeting) => void;
  openQualify: (row: QualifyRow) => void;
  openIntent: (alerts: AlertView[]) => void;
  openDeals: (rows: DealRow[], title: string) => void;
  openCloseDates: (deals: CloseDate[]) => void;
  askUpdate: (dealId: string) => void;
  resolveAlert: (id: string) => void;
  snoozeAlert: (id: string) => void;
  acceptSuggestion: (notificationId: string, hasOpenDeal: boolean) => void;
  dismissSuggestion: (notificationId: string) => void;
  skipCloseDatesThisWeek: () => void;
  /** The usual stage move for a deal, with its MEDDPICC check. */
  openMove: (dealId: string, to: string) => void;
  /** Not yet on the ask to move a deal after its demo: put away for that meeting. */
  skipMoveAsk: (meetingId: string) => void;
  clearCloseDate: (deal: CloseDate) => void;
  /** A sequence step that isn't a call or a touch; it moves the sequence on, so there's no undo. */
  completeStep: (taskId: string) => void;
  /** "Mark all done" and "Snooze all" on a group. */
  allDone: (tasks: TaskItem[]) => void;
  snoozeAll: (tasks: TaskItem[], until: Date) => void;
}

/** The same times wherever a row's work can be moved. */
export function snoozeChoices(ctx: RowContext, onPick: (until: Date) => void, label = "Snooze until"): ReactNode {
  return (
    <>
      <MenuLabel>{label}</MenuLabel>
      {SNOOZES.map((snooze) => (
        <MenuItem key={snooze.key} onSelect={() => onPick(snoozeTo(snooze.key, ctx.now, ctx.morningHour))}>
          {snooze.label}
        </MenuItem>
      ))}
    </>
  );
}

export function PrimaryLink({ to, ink, icon, children, tour, state }: { to: string; ink: Ink; icon?: ReactNode; children: ReactNode; tour?: string; state?: unknown }) {
  return (
    <Button asChild size="sm" variant={ink} data-tour={tour}>
      <Link to={to} state={state}>
        {icon}
        {children}
      </Link>
    </Button>
  );
}

export function MenuLink({ to, children, state }: { to: string; children: ReactNode; state?: unknown }) {
  return (
    <MenuItem asChild>
      <Link to={to} state={state}>
        {children}
      </Link>
    </MenuItem>
  );
}
