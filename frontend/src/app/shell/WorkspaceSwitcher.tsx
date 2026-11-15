import { Handshake, Megaphone, TrendingUp, type LucideIcon } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { Button, Segmented, Tooltip } from "@/shared/ui";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { HOME, LAST_WORKSPACE, WORKSPACES, offeredWorkspaces, setWorkingIn, type Workspace } from "@/shared/session/workspace";

const ICONS: Record<Workspace, LucideIcon> = { sales: TrendingUp, partner: Handshake, marketing: Megaphone };

/** One button per workspace the server offers this person (me.workspaces). The choice is remembered on every device. */
export function WorkspaceSwitcher({ workspace, collapsed, onNavigate }: { workspace: Workspace; collapsed?: boolean; onNavigate?: () => void }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const [, remember] = usePreference<Workspace | null>(LAST_WORKSPACE, null);
  const offered = offeredWorkspaces(me?.workspaces);
  const options = offered.map((id) => ({ value: id, label: WORKSPACES[id].label }));
  const go = (next: Workspace) => {
    if (next === workspace) return;
    remember(next);
    setWorkingIn(next);
    // The bell's alerts are the workspace's own, so what it holds from the other one is stale now.
    void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/inbox") });
    onNavigate?.();
    navigate(HOME[next], { state: { workspace: next } });
  };
  if (collapsed) {
    // Collapsed there is room for one icon: it moves on to the next workspace in the list.
    const at = offered.indexOf(workspace);
    const other = offered[(at + 1) % offered.length] ?? workspace;
    const Icon = ICONS[workspace];
    return (
      <Tooltip content={`In ${WORKSPACES[workspace].label}. Switch to ${WORKSPACES[other].label}`} side="right">
        <Button variant="ghost" size="icon" aria-label="Switch workspace" data-tour="workspace-switcher" onClick={() => go(other)}>
          <Icon />
        </Button>
      </Tooltip>
    );
  }
  return (
    <div className="shrink-0 px-3 pb-2" data-tour="workspace-switcher">
      <Segmented label="Workspace" options={options} value={workspace} onChange={go} className="w-full [&>button]:flex-1" />
    </div>
  );
}
