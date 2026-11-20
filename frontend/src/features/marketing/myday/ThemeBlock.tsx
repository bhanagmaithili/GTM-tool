import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { useRefreshTasks } from "@/features/tasks/useTaskActions";
import { useGetThemeTask, useSkipPeriod, useThemeAndStart } from "@/shared/api/generated/content/content";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";

const CURRENT = "current";
const OWN = "own";

/** The Choose-the-theme block of the Marketing My day drawer: the channel's top Up next ideas (rank 1 chosen), or your own words. Starting the draft is a PAID Studio run, so it asks first;
 *  nothing starts from opening the task. Renders nothing for any task that is not a sequence run's theme task. */
export function ThemeBlock({ taskId }: { taskId: string }) {
  const view = useGetThemeTask(taskId);
  const refresh = useRefreshTasks();
  const start = useThemeAndStart();
  const skip = useSkipPeriod();
  const [picked, setPicked] = useState<string | null>(null);
  const [own, setOwn] = useState("");
  const [asking, setAsking] = useState(false);
  const [skipping, setSkipping] = useState(false);
  const [reason, setReason] = useState("");
  const first = useRef<HTMLInputElement>(null);
  const block = useRef<HTMLElement>(null);
  const data = view.data;
  const ready = Boolean(data?.applies && data.task_open);
  useEffect(() => {
    if (!ready) return;
    const timer = setTimeout(() => !block.current?.contains(document.activeElement) && first.current?.focus(), 60); // after the drawer has taken its own focus; never while the person is already in the block
    return () => clearTimeout(timer);
  }, [ready, taskId]);
  if (!data || !data.applies) return null;
  const channel = data.channel_name || "channel";
  if (!data.task_open) return <p className="rounded-lg bg-surface-raised p-2.5 text-fg-muted">This period's theme is settled. The draft is on its way to Review &amp; send.</p>;

  const options = [...(data.current_theme ? [{ id: CURRENT, title: data.current_theme, label: "Theme already on this period" }] : []), ...(data.ideas ?? []).map((idea) => ({ id: idea.id, title: idea.title, label: `Up next ${idea.rank}` }))];
  const choice = picked ?? options[0]?.id ?? OWN;
  const ownText = own.trim();
  const chosen = choice === OWN ? ownText.length > 0 : true;
  const blocked = !data.can_act ? "Only the sequence's owner, an admin or whoever this task is assigned to can start the draft." : !data.has_agent ? "This sequence has no agent draft step. Write the theme on the run instead." : data.start_blocked;
  const done = async (message: string) => {
    toast.success(message);
    setAsking(false);
    setSkipping(false);
    refresh(taskId);
    await view.refetch();
  };
  const startDraft = async () => {
    try {
      await start.mutateAsync({ runId: data.run_id as string, data: { confirm_paid: true, ...(choice === OWN ? { own_theme: ownText } : choice === CURRENT ? {} : { backlog_item_id: choice }) } });
      await done("Theme saved. The agent is drafting");
    } catch (error) {
      setAsking(false);
      toast.error(error instanceof Error ? error.message : "The draft didn't start");
    }
  };
  const skipIt = async () => {
    try {
      await skip.mutateAsync({ runId: data.run_id as string, data: { reason: reason.trim() } });
      await done("This period is skipped");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't save");
    }
  };

  return (
    <section ref={block} aria-label="Choose the theme" className="flex flex-col gap-3 rounded-lg border border-line p-3">
      <div>
        <h3 className="font-medium text-fg">Choose the theme: {channel}</h3>
        <p className="text-xs text-fg-muted">
          {data.sequence_name} · period of {data.period_start}. The agent drafts after you choose.
        </p>
      </div>
      <fieldset className="flex flex-col gap-1.5">
        <legend className="sr-only">Theme for {channel}</legend>
        {options.map((option, index) => (
          <label key={option.id} className="flex items-start gap-2">
            <input ref={index === 0 ? first : undefined} type="radio" name="theme-choice" className="mt-1" checked={choice === option.id} onChange={() => setPicked(option.id)} aria-label={`${option.label}: ${option.title}`} />
            <span>
              <span className="block text-fg">{option.title}</span>
              <span className="block text-xs text-fg-muted">{option.label}</span>
            </span>
          </label>
        ))}
        {options.length === 0 ? <p className="text-fg-muted">Nothing is waiting in Up next for {channel}.</p> : null}
        <label className="flex items-start gap-2">
          <input ref={options.length === 0 ? first : undefined} type="radio" name="theme-choice" className="mt-1" checked={choice === OWN} onChange={() => setPicked(OWN)} aria-label="Write my own" />
          <span className="text-fg">Write my own</span>
        </label>
        {choice === OWN ? (
          <Field label="Your theme">
            <Textarea rows={2} maxLength={2000} value={own} onChange={(event) => setOwn(event.target.value)} placeholder="What this period is about" />
          </Field>
        ) : null}
      </fieldset>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" disabled={blocked !== null || !chosen} title={blocked ?? undefined} onClick={() => setAsking(true)}>
          Use this theme and start the draft
        </Button>
        <Button variant="ghost" disabled={!data.can_act} onClick={() => setSkipping((open) => !open)}>
          Skip this period
        </Button>
        <Link className="text-sm text-accent hover:underline" to={`/marketing/backlog?channel=${encodeURIComponent(channel)}`}>
          Open the {channel} backlog
        </Link>
      </div>
      {blocked ? <p className="text-xs text-fg-muted">{blocked}</p> : null}
      {skipping ? (
        <div className="flex flex-col gap-2">
          <Field label="Why skip this period?">
            <Textarea rows={2} maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          <div>
            <Button loading={skip.isPending} disabled={reason.trim().length < 3} onClick={() => void skipIt()}>
              Skip it
            </Button>
          </div>
        </div>
      ) : null}
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title="Start the draft?"
          description="This is a paid Studio run. The theme is saved on this period, then the agent drafts; nothing is posted or sent."
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" loading={start.isPending} onClick={() => void startDraft()}>
                Yes, start the paid draft
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">Theme: {choice === OWN ? ownText : (options.find((option) => option.id === choice)?.title ?? "")}. The draft lands in Review &amp; send for the approver.</p>
        </Dialog>
      ) : null}
    </section>
  );
}
