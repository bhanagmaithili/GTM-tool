import { AlarmClock, Check, Linkedin, Mail, Phone } from "lucide-react";
import { Link } from "react-router-dom";

import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { LocalTime } from "@/features/prospects/ProspectCells";
import { bucketOf, dueLabel, SNOOZES, snoozeTo } from "@/features/tasks/taskDue";
import type { FollowUp } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Avatar, Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, Tag, Tooltip } from "@/shared/ui";

interface Props {
  item: FollowUp;
  now: Date;
  morningHour: number;
  canAct: boolean;
  onCall: () => void;
  onTouch: (channel: TouchChannel) => void;
  onMove: (at: Date | null) => void;
}

/** The way to reach them: a call when there's a number, else an email, else LinkedIn. */
function Reach({ item, onCall, onTouch }: Pick<Props, "item" | "onCall" | "onTouch">) {
  const p = item.prospect;
  if (p.phone) {
    return (
      <Button size="sm" variant="primary" onClick={onCall}>
        <Phone /> Call
      </Button>
    );
  }
  if (p.email || p.linkedin_url) {
    return (
      <Tooltip content="No phone number on file: reach them here, then log it">
        <Button size="sm" onClick={() => onTouch(p.email ? "email" : "linkedin")}>
          {p.email ? <Mail /> : <Linkedin />} {p.email ? "Email" : "LinkedIn"}
        </Button>
      </Tooltip>
    );
  }
  return (
    <Tooltip content="No phone, email or LinkedIn on file">
      <span>
        <Button size="sm" disabled>
          <Phone /> Call
        </Button>
      </span>
    </Tooltip>
  );
}

/** A callback you promised: who, when, what you said last time, and the call button. */
export function FollowUpRow({ item, now, morningHour, canAct, onCall, onTouch, onMove }: Props) {
  const p = item.prospect;
  const late = bucketOf(item.due_at, now) === "overdue";
  return (
    <li className="group/row flex items-start gap-3 px-3 py-2.5 hover:bg-surface-raised">
      <Avatar name={p.name} size="sm" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Link to={`/prospects/${p.id}`} className="text-sm font-medium text-fg hover:underline">
            {p.name}
          </Link>
          <Tag color="amber">Callback</Tag>
          {p.timezone ? (
            <span className="text-xs">
              <LocalTime timezone={p.timezone} now={now} />
            </span>
          ) : null}
        </div>
        <div className="mt-0.5 truncate text-xs text-fg-muted">
          <span className={cn("sm:hidden", late ? "font-medium text-danger" : "text-warning")}>{dueLabel(item.due_at, now)} · </span>
          {[p.title, p.account?.name].filter(Boolean).join(" · ") || "No title"}
        </div>
        {item.note ? <p className="mt-0.5 line-clamp-1 text-xs text-fg-subtle">Last time: {item.note}</p> : null}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {canAct ? <Reach item={item} onCall={onCall} onTouch={onTouch} /> : null}
        <span className={cn("w-28 text-right text-xs whitespace-nowrap tabular-nums max-sm:hidden", late ? "font-medium text-danger" : "text-warning")}>{dueLabel(item.due_at, now)}</span>
        {canAct ? (
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon" variant="ghost" aria-label={`Move the follow-up with ${p.name}`} className="opacity-60 group-hover/row:opacity-100">
                <AlarmClock />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuLabel>Follow up</MenuLabel>
              {SNOOZES.map((snooze) => (
                <MenuItem key={snooze.key} onSelect={() => onMove(snoozeTo(snooze.key, now, morningHour))}>
                  {snooze.label}
                </MenuItem>
              ))}
              <MenuItem onSelect={() => onMove(null)}>
                <Check /> No follow-up needed
              </MenuItem>
            </MenuContent>
          </Menu>
        ) : null}
      </div>
    </li>
  );
}
