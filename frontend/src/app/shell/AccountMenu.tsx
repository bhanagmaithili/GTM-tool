import { ChevronsUpDown, LogOut, Moon, Sun } from "lucide-react";

import { cn } from "@/shared/lib/cn";
import { useTheme } from "@/shared/session/theme";
import { Avatar, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/shared/ui";
import { useAuth } from "@/shared/session/auth";
import { roleLabel } from "@/shared/session/roles";

/** Who you are, the theme, and sign out. */
export function AccountMenu({ collapsed = false }: { collapsed?: boolean }) {
  const { user, realUser, logout } = useAuth();
  const [theme, setTheme] = useTheme();
  const name = user?.name ?? user?.email ?? "You";

  return (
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
              <span className="block truncate text-2xs text-fg-muted uppercase">{roleLabel(user?.role)}</span>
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
        <MenuSeparator />
        <MenuItem onSelect={logout} className="text-danger [&_svg]:text-danger">
          <LogOut /> Sign out
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
