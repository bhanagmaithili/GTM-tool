import { Handshake, TrendingUp } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { Button, Segmented, Tooltip } from "@/shared/ui";
import { usePreference } from "@/shared/session/preferences";
import { HOME, LAST_WORKSPACE, setWorkingIn, type Workspace } from "@/shared/session/workspace";

const OPTIONS: { value: Workspace; label: string }[] = [
  { value: "sales", label: "Sales" },
  { value: "partner", label: "Partnerships" },
];

/** Sales | Partnerships, for the partnerships team only. The choice is remembered on every device. */
export function WorkspaceSwitcher({ workspace, collapsed, onNavigate }: { workspace: Workspace; collapsed?: boolean; onNavigate?: () => void }) {
  const navigate = useNavigate();
  const [, remember] = usePreference<Workspace | null>(LAST_WORKSPACE, null);
  const go = (next: Workspace) => {
    if (next === workspace) return;
    remember(next);
    setWorkingIn(next);
    onNavigate?.();
    navigate(HOME[next], { state: { workspace: next } });
  };
  if (collapsed) {
    const other = workspace === "partner" ? "sales" : "partner";
    const Icon = workspace === "partner" ? Handshake : TrendingUp;
    return (
      <Tooltip content={`In ${workspace === "partner" ? "Partnerships" : "Sales"}. Switch to ${other === "partner" ? "Partnerships" : "Sales"}`} side="right">
        <Button variant="ghost" size="icon" aria-label="Switch workspace" data-tour="workspace-switcher" onClick={() => go(other)}>
          <Icon />
        </Button>
      </Tooltip>
    );
  }
  return (
    <div className="shrink-0 px-3 pb-2" data-tour="workspace-switcher">
      <Segmented label="Workspace" options={OPTIONS} value={workspace} onChange={go} className="w-full [&>button]:flex-1" />
    </div>
  );
}
