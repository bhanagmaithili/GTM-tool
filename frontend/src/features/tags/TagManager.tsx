import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";

import { deleteTag, listTags, updateTag } from "@/shared/api/generated/tags/tags";
import type { TagRead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Input, Switch, toast } from "@/shared/ui";

function Row({ tag, canEdit, onChanged }: { tag: TagRead; canEdit: boolean; onChanged: () => void }) {
  const [name, setName] = useState(tag.name);
  const fail = (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't work");
  const save = async (patch: { name?: string; shared?: boolean }) => {
    try {
      await updateTag(tag.id, patch);
      onChanged();
    } catch (error) {
      setName(tag.name);
      fail(error);
    }
  };
  const remove = async () => {
    if (!window.confirm(`Delete ${tag.name}? It comes off ${formatNumber(tag.accounts)} accounts and ${formatNumber(tag.people)} people.`)) return;
    try {
      await deleteTag(tag.id);
      toast.success(`Deleted ${tag.name}`);
      onChanged();
    } catch (error) {
      fail(error);
    }
  };
  return (
    <li className="flex flex-wrap items-center gap-3 py-2">
      {canEdit ? (
        <Input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} onBlur={() => name.trim() && name.trim() !== tag.name && void save({ name: name.trim() })} aria-label={`Name of ${tag.name}`} className="w-48" />
      ) : (
        <span className="w-48 truncate text-fg">{tag.name}</span>
      )}
      <span className="text-xs text-fg-muted tabular-nums">
        {formatNumber(tag.accounts)} accounts · {formatNumber(tag.people)} people
      </span>
      {canEdit ? (
        <>
          <label className="ml-auto flex items-center gap-2 text-sm text-fg">
            Shared with the team
            <Switch label={`Share ${tag.name} with the team`} checked={tag.shared} onChange={(shared) => void save({ shared })} />
          </label>
          <Button size="icon-sm" variant="ghost" aria-label={`Delete ${tag.name}`} onClick={() => void remove()}>
            <Trash2 />
          </Button>
        </>
      ) : (
        <span className="ml-auto text-xs text-fg-subtle">Shared by {tag.owner ?? "a teammate"}</span>
      )}
    </li>
  );
}

/** My tags: rename, share with the team or keep private, delete. A shared tag of someone else is theirs to change (and an admin's). */
export function TagManager({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const tags = useQuery({ queryKey: ["tags"], queryFn: () => listTags() });
  const changed = () => {
    void queryClient.invalidateQueries({ queryKey: ["tags"] });
    void queryClient.invalidateQueries({ queryKey: ["tags-on"] });
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title="My tags" description="Only you see a tag until you share it with the team. Anyone can put a shared tag on records; only its owner changes or deletes it." footer={<Button onClick={onClose}>Done</Button>}>
      <ul className="flex max-h-96 flex-col divide-y divide-line overflow-y-auto" aria-label="Tags">
        {tags.isLoading ? <li className="py-2 text-sm text-fg-muted">Loading…</li> : null}
        {!tags.isLoading && !tags.data?.length ? <li className="py-2 text-sm text-fg-muted">No tags yet. Make one from Tag on an account or a prospect.</li> : null}
        {(tags.data ?? []).map((tag) => (
          <Row key={`${tag.id}:${tag.name}:${tag.shared}`} tag={tag} canEdit={tag.mine || Boolean(me?.is_admin && tag.shared)} onChanged={changed} />
        ))}
      </ul>
    </Dialog>
  );
}
