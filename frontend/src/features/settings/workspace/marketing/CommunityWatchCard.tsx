import { useQueryClient } from "@tanstack/react-query";
import { Plus, Radar } from "lucide-react";
import { useState } from "react";

import { getListWatchQueryKey, useAddWatch, useChangeWatch, useListWatch, useRemoveWatch } from "@/shared/api/generated/community/community";
import type { CommunityWatchCreate, CommunityWatchEntry, CommunityWatchList } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, ErrorState, Field, Input, Select, Skeleton, Switch, Tag, Textarea, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const KINDS = [
  { value: "subreddit", label: "Subreddit" },
  { value: "forum", label: "Forum" },
  { value: "slack", label: "Slack group" },
  { value: "linkedin", label: "LinkedIn group" },
  { value: "other", label: "Other" },
] as const;
const ROLES = [
  { value: "role:named_answerer", label: "The named answerer (a role)" },
  { value: "role:product", label: "The product reviewer (a role)" },
] as const;
type Kind = (typeof KINDS)[number]["value"];

interface Draft {
  name: string;
  kind: Kind;
  url: string;
  keywords: string;
  who: string; // "", "role:<role>" or "user:<id>"
  active: boolean;
}

const EMPTY: Draft = { name: "", kind: "subreddit", url: "", keywords: "", who: "", active: true };
const draftOf = (entry: CommunityWatchEntry): Draft => ({
  name: entry.name,
  kind: entry.kind,
  url: entry.url,
  keywords: entry.keywords ?? "",
  who: entry.answerer ? `user:${entry.answerer.id}` : entry.answerer_role ? `role:${entry.answerer_role}` : "",
  active: entry.active,
});
const bodyOf = (draft: Draft): CommunityWatchCreate => ({
  name: draft.name.trim(),
  kind: draft.kind,
  url: draft.url.trim(),
  keywords: draft.keywords.trim() || null,
  answerer_role: draft.who.startsWith("role:") ? (draft.who.slice(5) as CommunityWatchCreate["answerer_role"]) : null,
  answerer_user_id: draft.who.startsWith("user:") ? draft.who.slice(5) : null,
  active: draft.active,
});

/**
 * The places the community scout reads: a name, what kind of place it is, its link, the topics to look for and who answers there (a person, or a role).
 * Marketing reads it; admins and the head of marketing change it. The scout itself stays off until it is switched on in the Control panel, and nothing is posted.
 */
export function CommunityWatchCard() {
  const queryClient = useQueryClient();
  const query = useListWatch();
  const team = useListTeamMembers({ query: { staleTime: 300_000 } }).data;
  const add = useAddWatch();
  const change = useChangeWatch();
  const remove = useRemoveWatch();
  const [editing, setEditing] = useState<{ id: string | null; draft: Draft } | null>(null);
  const [tried, setTried] = useState(false);

  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error || !query.data) return <ErrorState title="The community watch list didn't load" />;
  const list = query.data;
  const saved = (next: CommunityWatchList) => queryClient.setQueryData(getListWatchQueryKey(), next);
  const fail = (error: unknown) => toast.error(isApiError(error) ? error.message : "Couldn't save that");
  const problem = editing && (!editing.draft.name.trim() ? "Give the community a name" : !/^https?:\/\/\S+$/.test(editing.draft.url.trim()) ? "Paste the community's web link" : null);

  const save = async () => {
    if (!editing) return;
    setTried(true);
    if (problem) return;
    try {
      const body = bodyOf(editing.draft);
      saved(editing.id ? await change.mutateAsync({ watchId: editing.id, data: body }) : await add.mutateAsync({ data: body }));
      toast.success(editing.id ? "Community saved" : "Community added");
      setEditing(null);
      setTried(false);
    } catch (error) {
      fail(error);
    }
  };
  const setActive = async (entry: CommunityWatchEntry, active: boolean) => {
    try {
      saved(await change.mutateAsync({ watchId: entry.id, data: { active } }));
    } catch (error) {
      fail(error);
    }
  };
  const drop = async (entry: CommunityWatchEntry) => {
    try {
      saved(await remove.mutateAsync({ watchId: entry.id }));
      toast.success("Community removed");
    } catch (error) {
      fail(error);
    }
  };
  const set = (patch: Partial<Draft>) => setEditing((current) => (current ? { ...current, draft: { ...current.draft, ...patch } } : current));

  return (
    <SettingsCard
      title="Community watch list"
      icon={<Radar aria-hidden className="size-4 text-fg-muted" />}
      description="The communities the community scout reads, the topics to look for and who answers there. Each question it finds becomes one card for that person. Nothing is posted."
      actions={
        list.can_edit ? (
          <Button size="sm" onClick={() => setEditing({ id: null, draft: EMPTY })}>
            <Plus />
            Add a community
          </Button>
        ) : undefined
      }
      readOnlyNote={list.can_edit ? undefined : "Only admins and the head of marketing change the watch list."}
    >
      {list.entries.length === 0 ? <p className="px-4 py-3 text-sm text-fg-muted">No community is on the list yet.</p> : null}
      {list.entries.map((entry) => (
        <SettingRow
          key={entry.id}
          label={
            <span className="flex flex-wrap items-center gap-2">
              {entry.name}
              <Tag color="gray">{KINDS.find((kind) => kind.value === entry.kind)?.label ?? entry.kind}</Tag>
              {entry.active ? null : <Tag color="amber">Not watched</Tag>}
            </span>
          }
          description={
            <>
              <a href={entry.url} target="_blank" rel="noreferrer noopener" className="text-accent underline break-all">
                {entry.url}
              </a>
              <span className="block">{entry.keywords ? `Topics: ${entry.keywords.replace(/\s*\n\s*/g, ", ")}` : "No topics set"}</span>
              <span className="block">{entry.answerer_now ? `Answers: ${entry.answerer_now.name}` : "Nobody named: its cards wait in the unassigned list"}</span>
            </>
          }
        >
          {list.can_edit ? (
            <span className="flex items-center gap-2">
              <Switch checked={entry.active} label={entry.active ? "Watching" : "Paused"} onChange={(next) => void setActive(entry, next)} />
              <Button size="sm" variant="ghost" onClick={() => setEditing({ id: entry.id, draft: draftOf(entry) })}>
                Edit
              </Button>
              <Button size="sm" variant="ghost" onClick={() => void drop(entry)} aria-label={`Remove ${entry.name}`}>
                Remove
              </Button>
            </span>
          ) : null}
        </SettingRow>
      ))}
      {editing ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setEditing(null)}
          title={editing.id ? "Edit community" : "Add a community"}
          description="Where the scout looks, what it looks for and who answers."
          footer={
            <>
              {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
              <Button onClick={() => setEditing(null)}>Cancel</Button>
              <Button variant="primary" loading={add.isPending || change.isPending} onClick={() => void save()}>
                Save
              </Button>
            </>
          }
        >
          <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Name">
                <Input value={editing.draft.name} onChange={(event) => set({ name: event.target.value })} placeholder="r/sales" />
              </Field>
              <Field label="Kind">
                <Select value={editing.draft.kind} onChange={(event) => set({ kind: event.target.value as Kind })}>
                  {KINDS.map((kind) => (
                    <option key={kind.value} value={kind.value}>
                      {kind.label}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <Field label="Link">
              <Input value={editing.draft.url} onChange={(event) => set({ url: event.target.value })} placeholder="https://" inputMode="url" />
            </Field>
            <Field label="Topics to look for (one per line)">
              <Textarea rows={3} value={editing.draft.keywords} onChange={(event) => set({ keywords: event.target.value })} placeholder="implementation timelines" />
            </Field>
            <Field label="Who answers here">
              <Select value={editing.draft.who} onChange={(event) => set({ who: event.target.value })}>
                <option value="">Nobody named yet</option>
                {ROLES.map((role) => (
                  <option key={role.value} value={role.value}>
                    {role.label}
                  </option>
                ))}
                {team?.map((person) => (
                  <option key={person.id} value={`user:${person.id}`}>
                    {person.name}
                  </option>
                ))}
              </Select>
            </Field>
          </form>
        </Dialog>
      ) : null}
    </SettingsCard>
  );
}
