import { Switch, toast } from "@/shared/ui";
import { type TodoSettings, useSaveTodoSettings } from "./todoApi";

/** Admins: the two switches behind My day as the to-do list. The first only makes tasks. The second asks the Marketing agent for ideas (a Studio run per channel, which spends), so it shows how many channels it would ask before it is turned on. */
export function TodoSwitchesCard({ settings }: { settings: TodoSettings }) {
  const save = useSaveTodoSettings();
  const change = async (data: { todo_on?: boolean; auto_suggest_on?: boolean }) => {
    try {
      await save.mutateAsync(data);
      toast.success("Saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  return (
    <section className="flex flex-col gap-3 rounded-lg border border-line-subtle bg-surface p-4" aria-label="My day to-do switches">
      <p className="text-sm font-medium">My day to-do</p>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">Show ideas to review, themes to give and ideas to approve in My day</p>
          <p className="text-sm text-fg-muted">One item per channel, each opening that channel's Backlog. Tasks only: nothing is sent and nothing is spent.</p>
        </div>
        <Switch label="Show ideas to review, themes to give and ideas to approve in My day" checked={settings.todo_on} disabled={save.isPending} onChange={(on) => void change({ todo_on: on })} />
      </div>
      <div className="flex items-start justify-between gap-3 border-t border-line-subtle pt-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">Ask the Marketing agent for ideas when a channel needs a theme</p>
          <p className="text-sm text-fg-muted">
            This spends one Studio run per channel asked. It would ask {settings.would_ask} {settings.would_ask === 1 ? "channel" : "channels"} right now
            {settings.would_ask_channels.length ? `: ${settings.would_ask_channels.join(", ")}` : ""}.
            {settings.slot_ready ? "" : " The Studio slot is off in Settings, so nothing is asked until it is on."} Turn it on only when Rakesh says so.
          </p>
        </div>
        <Switch label="Ask the Marketing agent for ideas when a channel needs a theme" checked={settings.auto_suggest_on} disabled={save.isPending} onChange={(on) => void change({ auto_suggest_on: on })} />
      </div>
    </section>
  );
}
