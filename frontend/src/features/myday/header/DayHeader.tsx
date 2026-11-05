import { Footprints, History, Keyboard, ListChecks, MoreHorizontal, PhoneCall, Plus } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { Button, Menu, MenuContent, MenuItem, MenuTrigger, Tooltip } from "@/shared/ui";
import type { DayFilter } from "../queue/dayFilter";
import { Greyed } from "../queue/QueueRow";

export interface HeaderPrimary {
  label: string;
  to?: string;
  onClick?: () => void;
  icon?: ReactNode;
}

interface Props {
  title: string;
  date: string;
  counts: { overdue: number; today: number; meetings: number; toApprove: number | null };
  primary: HeaderPrimary | null;
  /** "Start calling" when it isn't the main button already. */
  dialCount: number;
  stepCount: number;
  tasksHref: string;
  canAct: boolean;
  alert: ReactNode;
  /** Filter the queue to what a count counts, and scroll to it. */
  onFilter: (filter: DayFilter) => void;
  onNewTask: () => void;
  onSteps: () => void;
  onDial: () => void;
  onShortcuts: () => void;
}

function HeaderButton({ primary, ink, className }: { primary: HeaderPrimary; ink: boolean; className?: string }) {
  const variant = ink ? "primary" : "secondary";
  if (primary.to) {
    return (
      <Button asChild size="sm" variant={variant} className={className}>
        <Link to={primary.to}>
          {primary.icon}
          {primary.label}
        </Link>
      </Button>
    );
  }
  return (
    <Button size="sm" variant={variant} className={className} onClick={primary.onClick}>
      {primary.icon}
      {primary.label}
    </Button>
  );
}

function Count({ children, onClick, to, danger }: { children: ReactNode; onClick?: () => void; to?: string; danger?: boolean }) {
  const look = cn("tabular-nums hover:underline", danger ? "font-medium text-danger" : "text-fg-muted");
  return to ? (
    <Link to={to} className={look}>
      {children}
    </Link>
  ) : (
    <button type="button" onClick={onClick} className={look}>
      {children}
    </button>
  );
}

/** Whose day, how much of it there is, and the one thing to start with. */
export function DayHeader({ title, date, counts, primary, dialCount, stepCount, tasksHref, canAct, alert, onFilter, onNewTask, onSteps, onDial, onShortcuts }: Props) {
  const showDialInMenu = canAct && dialCount > 0 && !primary?.label.startsWith("Start calling");
  return (
    <header className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h1 className="min-w-0 text-base font-semibold text-fg">
          {title} <span className="font-normal text-fg-subtle">· {date}</span>
        </h1>
        <div className="flex items-center gap-1.5">
          {primary && canAct ? <HeaderButton primary={primary} ink={false} className="max-md:hidden" /> : null}
          {primary && !canAct ? (
            <Greyed className="max-md:hidden">
              <HeaderButton primary={primary} ink={false} />
            </Greyed>
          ) : null}
          {canAct ? (
            <Tooltip content="New task">
              <Button size="icon-sm" aria-label="New task" onClick={onNewTask}>
                <Plus />
              </Button>
            </Tooltip>
          ) : null}
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon-sm" aria-label="More">
                <MoreHorizontal />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem asChild>
                <Link to={tasksHref}>
                  <ListChecks /> All tasks
                </Link>
              </MenuItem>
              <MenuItem asChild>
                <Link to={tasksHref.startsWith("/partners") ? "/partners/activity-history" : "/activity-history"}>
                  <History /> Activity history
                </Link>
              </MenuItem>
              {showDialInMenu ? (
                <MenuItem onSelect={onDial}>
                  <PhoneCall /> Start calling ({dialCount})
                </MenuItem>
              ) : null}
              {canAct && stepCount && !primary?.label.startsWith("Work through") ? (
                <MenuItem onSelect={onSteps}>
                  <Footprints /> Work through steps ({stepCount})
                </MenuItem>
              ) : null}
              {canAct ? (
                <MenuItem onSelect={onShortcuts}>
                  <Keyboard /> Keyboard shortcuts
                </MenuItem>
              ) : null}
            </MenuContent>
          </Menu>
        </div>
      </div>
      <p data-tour="myday-counts" className="flex flex-wrap items-center gap-x-1.5 text-xs text-fg-subtle">
        <Count danger={counts.overdue > 0} onClick={() => onFilter("overdue")}>
          {counts.overdue} overdue
        </Count>
        ·
        <Count onClick={() => onFilter("today")}>{counts.today} today</Count>
        ·
        <Count to="/meetings">
          {counts.meetings} {counts.meetings === 1 ? "meeting" : "meetings"}
        </Count>
        {counts.toApprove !== null ? (
          <>
            ·<Count onClick={() => onFilter("approve")}>{counts.toApprove} to approve</Count>
          </>
        ) : null}
      </p>
      {canAct ? alert : null}
      {primary && canAct ? (
        <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-surface p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:hidden">
          <HeaderButton primary={primary} ink className="w-full" />
        </div>
      ) : null}
    </header>
  );
}
