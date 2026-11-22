import { Button, Skeleton, toast } from "@/shared/ui";
import { useMe } from "@/shared/session/me";
import { useResearchAuto, useSaveResearchAuto } from "../contentplan/planApi";

/** The CEO's setting "Research runs by itself on new slots" (ships OFF): with it on, a slot made on a Live channel whose Research step names the Research agent starts one paid Studio run without anyone pressing anything, behind the same
 *  switch, daily cap and Live gates as every real call. Marketing admins see it; only the CEO changes it. "Run research now" on a slot works whatever it says. */
export function ResearchAutoRow() {
  const query = useResearchAuto();
  const save = useSaveResearchAuto();
  const { data: me } = useMe();
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  if (query.isError || !query.data) return null; // not a marketing admin: no row
  const on = query.data.on;
  const ceo = me?.role === "ceo";
  return (
    <section className="flex flex-col gap-2 border-t border-line-subtle pt-3" aria-label="Research runs by itself">
      <h3 className="text-xs font-semibold">Research runs by itself on new slots</h3>
      <p className="text-xs text-fg-muted">{on ? "On: " : "Off: "}{on ? "when a slot is made on a Live channel, its research starts once by itself (a paid Studio run, within the daily cap)." : "research only starts when a person presses Run research now on a slot."}</p>
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" variant={on ? "secondary" : "primary"} disabled={!ceo || save.isPending} loading={save.isPending} onClick={() => save.mutate(!on, { onSuccess: () => toast.success(on ? "Research no longer starts by itself." : "Research now starts by itself on new slots.") })}>{on ? "Turn off" : "Turn on"}</Button>
        {!ceo ? <span className="text-xs text-fg-muted" data-testid="research-auto-ceo">Only the CEO changes this.</span> : null}
      </div>
    </section>
  );
}
