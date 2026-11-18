import { useMe } from "@/shared/session/me";
import { Dialog } from "@/shared/ui";
import { AcceptStepCard } from "./AcceptStepCard";
import { type BacklogChannel, useAcceptStep } from "./backlogApi";
import { TodoSwitchesCard } from "./TodoSwitchesCard";
import { useTodoSettings } from "./todoApi";
import { WritingGuidelinesCard } from "./WritingGuidelinesCard";

/** Channel settings in a side drawer: who owns the channel and, for admins, the optional approval step for the agent's suggestions. The header's "Channel settings" button opens it. */
export function ChannelSettingsDrawer({ channel, open, onOpenChange }: { channel: BacklogChannel; open: boolean; onOpenChange: (open: boolean) => void }) {
  const { data: me } = useMe();
  const step = useAcceptStep();
  const todo = useTodoSettings(Boolean(me?.is_admin));
  return (
    <Dialog open={open} onOpenChange={onOpenChange} side="right" title={`${channel.name}: settings`}>
      <div className="flex flex-col gap-4">
        <dl className="flex flex-col gap-1 text-sm">
          <dt className="text-fg-muted">Owner</dt>
          <dd>{channel.owner ? channel.owner.name : (channel.owner_note ?? "No owner named yet")}</dd>
        </dl>
        <WritingGuidelinesCard channelId={channel.id} />
        {me?.is_admin && todo.data ? <TodoSwitchesCard settings={todo.data} /> : null}
        {me?.is_admin && step.data ? <AcceptStepCard key={String(step.data.on) + (step.data.role ?? step.data.approver?.id ?? "")} step={step.data} /> : <p className="text-sm text-fg-muted">The approval step is set by an admin.</p>}
      </div>
    </Dialog>
  );
}
