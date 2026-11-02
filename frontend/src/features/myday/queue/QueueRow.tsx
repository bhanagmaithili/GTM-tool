import { AlarmClock, MoreHorizontal } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { Button, Menu, MenuContent, MenuTrigger, Tag } from "@/shared/ui";
import type { RowParts } from "./kinds/shared";

export function RowMenu({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="icon-sm" variant="ghost" aria-label={label} className="opacity-60 group-hover/row:opacity-100">
          <MoreHorizontal />
        </Button>
      </MenuTrigger>
      <MenuContent>{children}</MenuContent>
    </Menu>
  );
}

function RowSnooze({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" variant="ghost" aria-label={`Snooze ${title}`}>
          <AlarmClock />
          <span className="max-md:hidden">Snooze</span>
        </Button>
      </MenuTrigger>
      <MenuContent>{children}</MenuContent>
    </Menu>
  );
}

/** On a day you can only read, the buttons still show, so you see what this person sees. `inert` takes them out of clicks and the keyboard. */
export function Greyed({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div {...{ inert: "" }} aria-hidden="true" className={cn("flex shrink-0 items-center gap-1 opacity-50", className)}>
      {children}
    </div>
  );
}

interface Props {
  parts: RowParts;
  id: string;
  canAct: boolean;
  focused: boolean;
  /** This row's main action is the page's one ink button. */
  ink: boolean;
  onFocus?: () => void;
  /** Anchors for training: the row, and the older name the same spot had. */
  tour?: string;
  tourInner?: string;
  lead?: ReactNode;
  leaving?: boolean;
}

/** The one shape everything that needs you takes: what it is, why, when, and the one thing to do. */
export function QueueRow({ parts, id, canAct, focused, ink, onFocus, tour, tourInner, lead, leaving }: Props) {
  const { title, href, subtitle, tag, agent, due, primary, snooze, menu, mark, label } = parts;
  const rest = (
    <>
      {snooze ? <RowSnooze title={title}>{snooze}</RowSnooze> : null}
      {menu ? <RowMenu label={`More for ${title}`}>{menu}</RowMenu> : <span aria-hidden className="size-7 max-md:hidden" />}
    </>
  );
  const titleClass = "truncate text-sm font-medium text-fg max-md:w-full";
  return (
    <li
      aria-label={label}
      data-queue-id={leaving ? undefined : id}
      data-tour={tour}
      onMouseDown={onFocus}
      className={cn("group/row relative flex min-w-0 items-center gap-3 px-3 py-2.5 hover:bg-surface-hover", focused && "bg-surface-hover", leaving && "pointer-events-none opacity-0 transition-opacity duration-200")}
    >
      {focused ? <span aria-hidden className="absolute inset-y-0 left-0 w-0.5 bg-accent" /> : null}
      {lead}
      <span aria-hidden className="grid size-4 shrink-0 place-items-center text-fg-muted [&_svg]:size-4">
        {mark}
      </span>
      <div className="min-w-0 flex-1" data-tour={tourInner}>
        <div className="flex min-w-0 items-center gap-x-2 max-md:flex-wrap">
          {href ? (
            <Link to={href} state={{ backTo: "/my-day", backLabel: "My day" }} className={cn(titleClass, "hover:underline")}>
              {title}
            </Link>
          ) : (
            <span className={titleClass}>{title}</span>
          )}
          {tag ? (
            <span className="shrink-0">
              <Tag color={tag.color}>{tag.label}</Tag>
            </span>
          ) : null}
          {agent ? <span className="shrink-0 text-xs whitespace-nowrap text-fg-subtle max-md:hidden">{agent}</span> : null}
        </div>
        {subtitle || due ? (
          <p className="truncate text-xs text-fg-muted">
            {due ? <span className={cn("mr-1.5 md:hidden", due.late && "font-medium text-danger")}>{due.label}</span> : null}
            {subtitle}
          </p>
        ) : null}
      </div>
      {due ? <span className={cn("shrink-0 text-right text-xs whitespace-nowrap tabular-nums max-md:hidden", due.late ? "font-medium text-danger" : "text-fg-muted")}>{due.label}</span> : null}
      {canAct ? (
        <div className="flex shrink-0 items-center gap-1" data-row-primary>
          {primary?.(ink ? "primary" : "secondary")}
          {rest}
        </div>
      ) : primary ? (
        <Greyed>
          {primary("secondary")}
          {rest}
        </Greyed>
      ) : null}
    </li>
  );
}
