import { Check, ChevronsUpDown, Eye, LogOut, Moon, Sun, Undo2 } from "lucide-react";
import { useState } from "react";

import { cn } from "@/shared/lib/cn";
import { useTheme } from "@/shared/session/theme";
import { Avatar, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/shared/ui";
import { useAuth } from "@/shared/session/auth";
import { ViewAsPersonDialog } from "./ViewAs";

const ROLES = ["admin", "ae", "sdr", "marketing"] as const;

/** Who you are, the theme, view-as previews for admins, and sign out. */
export function AccountMenu({ collapsed = false }: { collapsed?: boolean }) {
  const { user, realUser, logout, isSuperAdmin, viewAsRole, setViewAsRole, isImpersonating, stopImpersonating } = useAuth();
  const [theme, setTheme] = useTheme();
  const [pickingPerson, setPickingPerson] = useState(false);
  const canImpersonate = realUser?.role === "admin" || realUser?.role === "superadmin";
  const name = user?.name ?? user?.email ?? "You";

  return (
    <>
      <Menu>
        <MenuTrigger
          className={cn(
            "flex w-full min-w-0 items-center gap-2 rounded-md p-1.5 text-left hover:bg-surface-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            collapsed && "justify-center",
          )}
          aria-label={`Account menu — ${name}`}
        >
          <Avatar name={name} />
          {collapsed ? null : (
            <>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-fg">{name}</span>
                <span className="block truncate text-2xs text-fg-muted uppercase">{(user?.role ?? "").replace("_", " ")}</span>
              </span>
              <ChevronsUpDown className="size-3.5 shrink-0 text-fg-subtle" />
            </>
          )}
        </MenuTrigger>
        <MenuContent align="start" side="top" className="w-64">
          <div className="px-2 py-1.5">
            <p className="truncate text-sm font-medium">{realUser?.name ?? name}</p>
            <p className="truncate text-xs text-fg-muted">{realUser?.email}</p>
          </div>
          <MenuSeparator />
          <MenuItem onSelect={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun /> : <Moon />} {theme === "dark" ? "Light mode" : "Dark mode"}
          </MenuItem>
          {isImpersonating ? (
            <MenuItem onSelect={stopImpersonating}>
              <Undo2 /> Back to {realUser?.name?.split(" ")[0] ?? "yourself"}
            </MenuItem>
          ) : null}
          {canImpersonate && !isImpersonating ? (
            <MenuItem onSelect={() => setPickingPerson(true)}>
              <Eye /> View as a teammate…
            </MenuItem>
          ) : null}
          {isSuperAdmin && !isImpersonating ? (
            <>
              <MenuSeparator />
              <MenuLabel>Preview as role</MenuLabel>
              {ROLES.map((role) => {
                const active = (viewAsRole ?? realUser?.role) === role;
                return (
                  <MenuItem key={role} onSelect={() => setViewAsRole(role === realUser?.role ? null : role)}>
                    <Check className={cn(!active && "invisible")} />
                    <span className="uppercase">{role}</span>
                  </MenuItem>
                );
              })}
            </>
          ) : null}
          <MenuSeparator />
          <MenuItem onSelect={logout} className="text-danger [&_svg]:text-danger">
            <LogOut /> Sign out
          </MenuItem>
        </MenuContent>
      </Menu>
      <ViewAsPersonDialog open={pickingPerson} onOpenChange={setPickingPerson} />
    </>
  );
}
