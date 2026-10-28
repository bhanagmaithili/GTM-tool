import { Plus } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { useMe } from "@/shared/session/me";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, Tooltip } from "@/shared/ui";
import { createActionsFor } from "./nav";

/** The "+" menu: create a deal, prospect, meeting or task from anywhere. */
export function QuickCreate({ variant = "icon" }: { variant?: "icon" | "full" }) {
  const navigate = useNavigate();
  const { data: me } = useMe();
  const actions = createActionsFor(Boolean(me?.is_admin), me?.in_team !== false);
  return (
    <Menu>
      <Tooltip content="Create" side="bottom">
        <MenuTrigger asChild>
          {variant === "full" ? (
            <Button variant="primary" size="sm" className="w-full">
              <Plus /> New
            </Button>
          ) : (
            <Button variant="secondary" size="icon" aria-label="Create">
              <Plus />
            </Button>
          )}
        </MenuTrigger>
      </Tooltip>
      <MenuContent align="start" className="w-64">
        <MenuLabel>Create</MenuLabel>
        {actions.map(({ label, hint, icon: Icon, to }) => (
          <MenuItem key={to} onSelect={() => navigate(to)} className="h-auto py-1.5">
            <Icon />
            <span className="flex min-w-0 flex-col">
              <span>{label}</span>
              <span className="truncate text-xs text-fg-muted">{hint}</span>
            </span>
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}
