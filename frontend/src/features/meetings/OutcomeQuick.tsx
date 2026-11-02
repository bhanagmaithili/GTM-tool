import { Check, ChevronDown } from "lucide-react";

import type { PicklistOption } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/shared/ui";
import type { MeetingActions } from "./useMeetingActions";

interface Props {
  meetingId: string;
  status: string;
  outcomes: PicklistOption[] | undefined;
  actions: MeetingActions;
  disabled?: boolean;
  /** The main action on the page, drawn in ink. */
  variant?: "primary" | "secondary";
}

/** One click for "it happened", the menu for everything else. */
export function OutcomeQuick({ meetingId, status, outcomes, actions, disabled, variant }: Props) {
  const held = outcomes?.find((option) => option.flags?.held);
  const others = (outcomes ?? []).filter((option) => option !== held);
  return (
    <div className="inline-flex items-center">
      {held ? (
        <Button size="sm" variant={variant} disabled={disabled} onClick={() => void actions.setOutcome(meetingId, held.value, held.label, status)} className="rounded-r-none">
          <Check /> {held.label}
        </Button>
      ) : null}
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" disabled={disabled} aria-label="Other outcomes" className={held ? "-ml-px rounded-l-none px-1.5" : undefined}>
            {held ? <ChevronDown /> : "Log outcome"}
          </Button>
        </MenuTrigger>
        <MenuContent align="end">
          <MenuLabel>What happened?</MenuLabel>
          {others.map((option) => (
            <MenuItem key={option.value} onSelect={() => void actions.setOutcome(meetingId, option.value, option.label, status)}>
              <span className="flex flex-col">
                <span>{option.label}</span>
                {option.hint ? <span className="text-xs text-fg-muted">{option.hint}</span> : null}
              </span>
            </MenuItem>
          ))}
        </MenuContent>
      </Menu>
    </div>
  );
}
