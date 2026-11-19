import { AlarmClock, Check, Undo2 } from "lucide-react";

import type { InboxItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatRelative } from "@/shared/lib/format";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, Tag, Tooltip, type TagColor } from "@/shared/ui";
import { snoozeOptions } from "./snooze";
import type { useInboxActions } from "./useInboxActions";

const PRIORITY: Record<InboxItem["priority"], TagColor> = { urgent: "red", normal: "amber", fyi: "gray" };

interface Props {
  item: InboxItem;
  actions: ReturnType<typeof useInboxActions>;
  now: Date;
  compact?: boolean;
}

/** One inbox item: what it is, when, and done / snooze / back, plus the one-click action when it offers one. */
export function InboxItemRow({ item, actions, now, compact = false }: Props) {
  const finished = Boolean(item.done_at);
  const text = (
    <>
      <span className="flex flex-wrap items-center gap-1.5">
        <Tag color={PRIORITY[item.priority]}>{item.kind_label}</Tag>
        <span className="text-sm text-fg">{item.title}</span>
      </span>
      {item.body && !compact ? <span className="mt-0.5 line-clamp-2 block text-xs font-normal text-fg-muted">{item.body}</span> : null}
      <span className="mt-0.5 block text-xs font-normal text-fg-subtle">
        {formatRelative(item.created_at, now)}
        {item.link || item.can_accept ? null : " · Nothing to open, this one is for your information"}
      </span>
    </>
  );
  return (
    <li className={cn("group flex items-start gap-3 py-2.5", !item.read && !finished && "font-medium")}>
      <span aria-hidden className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", item.read || finished ? "bg-transparent" : "bg-accent")} />
      {item.link ? (
        <button type="button" onClick={() => actions.open(item)} className="min-w-0 flex-1 text-left">
          {text}
        </button>
      ) : (
        <div className="min-w-0 flex-1 text-left">{text}</div>
      )}
      <div className="flex shrink-0 items-center gap-1">
        {item.can_accept ? (
          <Button size="sm" variant="primary" loading={actions.accept.isPending} onClick={() => actions.accept.mutate(item.id)}>
            Create deal
          </Button>
        ) : null}
        {finished ? (
          <Tooltip content="Back to the inbox">
            <Button size="icon-sm" variant="ghost" aria-label="Back to the inbox" onClick={() => actions.restore.mutate(item.id)}>
              <Undo2 />
            </Button>
          </Tooltip>
        ) : (
          <>
            <Menu>
              <Tooltip content="Snooze">
                <MenuTrigger asChild>
                  <Button size="icon-sm" variant="ghost" aria-label="Snooze">
                    <AlarmClock />
                  </Button>
                </MenuTrigger>
              </Tooltip>
              <MenuContent>
                <MenuLabel>Bring it back</MenuLabel>
                {snoozeOptions(now).map((option) => (
                  <MenuItem key={option.label} onSelect={() => actions.snooze.mutate({ id: item.id, until: option.until })}>
                    {option.label}
                  </MenuItem>
                ))}
              </MenuContent>
            </Menu>
            <Tooltip content="Done">
              <Button size="icon-sm" variant="ghost" aria-label="Done" onClick={() => actions.done.mutate(item.id)}>
                <Check />
              </Button>
            </Tooltip>
          </>
        )}
      </div>
    </li>
  );
}
