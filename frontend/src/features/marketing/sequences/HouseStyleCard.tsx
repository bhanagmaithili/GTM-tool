import { GuidelineBox } from "../backlog/GuidelineBox";
import { useGuidelineSettings, useHouseStyle, useSaveGuidelineSettings, useSaveHouseStyle } from "../backlog/guidelinesApi";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useMe } from "@/shared/session/me";
import { MultiSelect, Switch, toast } from "@/shared/ui";

/** The house style box on Marketing > Sequences (the page's settings): the house style every agent is told to write in, and, for admins, the switch that sends it and the people who edit it. Words only: nothing is sent while the switch is off, and facts and claims stay hard limits. */
export function HouseStyleCard() {
  const { data: me } = useMe();
  const isAdmin = Boolean(me?.is_admin);
  const house = useHouseStyle();
  const save = useSaveHouseStyle();
  const settings = useGuidelineSettings(isAdmin);
  const change = useSaveGuidelineSettings();
  const { data: team } = useListTeamMembers({ query: { staleTime: 300_000, enabled: isAdmin } });
  const update = async (data: { on?: boolean; house_editor_ids?: string[] }) => {
    try {
      await change.mutateAsync(data);
      toast.success("Saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  if (house.error) return <p className="text-sm text-danger">The house style could not be read: {house.error instanceof Error ? house.error.message : "try again"}</p>;
  if (!house.data) return <p className="text-sm text-fg-muted">Checking the house style…</p>;
  return (
    <div className="flex flex-col gap-3">
      <GuidelineBox
        key={`${house.data.edited_at ?? ""}:${house.data.can_edit}`}
        title="House style"
        help="How all of Marketing writes: tone, words to use and avoid. The agents are told this for every draft and idea request once the switch below is on. Each channel has its own guidelines too, in Channel settings on Marketing > Plan > Backlog. Approved facts, client permissions and competitor claims stay hard limits and win over any style."
        guideline={house.data}
        save={(text) => save.mutateAsync(text)}
        saving={save.isPending}
        editors="An admin or someone an admin listed"
      />
      {isAdmin && settings.data ? (
        <section className="flex flex-col gap-3 rounded-lg border border-line-subtle bg-surface p-4" aria-label="Writing guidelines switch">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-sm font-medium">Send the house style and channel guidelines to the agents</p>
              <p className="text-sm text-fg-muted">{settings.data.on ? "On now: each request to the Marketing agents carries the house style and channel guidelines." : "Off now: the agents are not told your rules, and the Checker judges drafts against rules they never saw."} Words only; nothing is posted or published.</p>
            </div>
            <Switch label="Send the house style and channel guidelines to the agents" checked={settings.data.on} disabled={change.isPending} onChange={(on) => void update({ on })} />
          </div>
          <div className="flex flex-col gap-1 border-t border-line-subtle pt-3">
            <p className="text-sm font-medium">Who edits the house style</p>
            <p className="text-sm text-fg-muted">Admins always can. Add the people who may too.</p>
            <MultiSelect label="House style editors" options={(team ?? []).map((person) => ({ value: person.id, label: person.name }))} value={settings.data.house_editor_ids} onChange={(ids) => void update({ house_editor_ids: ids })} />
            <p className="text-xs text-fg-muted">{settings.data.house_editor_names.length ? settings.data.house_editor_names.join(", ") : "Only admins edit it for now."}</p>
          </div>
        </section>
      ) : null}
    </div>
  );
}
