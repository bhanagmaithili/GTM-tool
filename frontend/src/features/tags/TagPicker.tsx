import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Tag as TagIcon, Users } from "lucide-react";
import { useState } from "react";

import { createTag, listTags, removeTag } from "@/shared/api/generated/tags/tags";
import type { TagRead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { Button, Input, Popover, PopoverContent, PopoverTrigger, Segmented, Switch, toast } from "@/shared/ui";
import { TagManager } from "./TagManager";
import { useApplyTag, type TagTargets } from "./useApplyTag";

interface Props {
  /** Who gets the tag: fixed for a record, or worked out when picked (a list's selection). */
  targets: TagTargets | (() => Promise<TagTargets>);
  /** In a list's bar: offer taking a tag off as well as putting it on. */
  bulk?: boolean;
  /** Tags the record already carries, left out of the list. */
  hide?: string[];
  onDone?: () => void;
  label?: string;
  size?: "sm" | "md";
}

const MINE = "text-sm text-fg-muted";

/** Pick one of my tags (or the team's shared ones), or make a new one, and put it on. */
export function TagPicker({ targets, bulk = false, hide = [], onDone, label = "Tag", size = "sm" }: Props) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"add" | "remove">("add");
  const [name, setName] = useState("");
  const [shared, setShared] = useState(false);
  const [managing, setManaging] = useState(false);
  const tags = useQuery({ queryKey: ["tags"], queryFn: () => listTags(), staleTime: 60_000, enabled: open });
  const { apply, dialog } = useApplyTag(() => {
    setOpen(false);
    onDone?.();
  });
  const resolve = async () => (typeof targets === "function" ? targets() : targets);
  const choose = async (tag: TagRead) => {
    const who = await resolve();
    if (mode === "remove") {
      try {
        await removeTag(tag.id, { account_ids: who.account_ids ?? [], prospect_ids: who.prospect_ids ?? [] });
        toast.success(`Took ${tag.name} off`);
        void queryClient.invalidateQueries({ queryKey: ["tags-on"] });
        void queryClient.invalidateQueries({ queryKey: ["tags"] });
        setOpen(false);
        onDone?.();
      } catch (error) {
        toast.error(isApiError(error) ? error.message : "The tag wasn't taken off");
      }
      return;
    }
    await apply(tag, who);
  };
  const make = async () => {
    try {
      const tag = await createTag({ name: name.trim(), shared });
      setName("");
      setShared(false);
      void queryClient.invalidateQueries({ queryKey: ["tags"] });
      await choose(tag);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The tag wasn't made");
    }
  };
  const list = (tags.data ?? []).filter((tag) => !hide.includes(tag.id));

  return (
    <>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button size={size === "sm" ? "sm" : undefined} variant="secondary">
            <TagIcon /> {label}
          </Button>
        </PopoverTrigger>
        <PopoverContent side="top" align="start" className="w-72">
          <div className="flex flex-col gap-2">
            {bulk ? <Segmented label="Add or take off" value={mode} onChange={setMode} options={[{ value: "add", label: "Add" }, { value: "remove", label: "Take off" }]} /> : null}
            <ul className="flex max-h-56 flex-col overflow-y-auto" aria-label="Tags">
              {tags.isLoading ? <li className={cn(MINE, "px-2 py-1")}>Loading…</li> : null}
              {!tags.isLoading && !list.length ? <li className={cn(MINE, "px-2 py-1")}>{tags.data?.length ? "Nothing else to add." : "No tags yet. Make one below."}</li> : null}
              {list.map((tag) => (
                <li key={tag.id}>
                  <button type="button" onClick={() => void choose(tag)} className="flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay focus-visible:bg-surface-overlay focus-visible:outline-none">
                    <span className="truncate">{tag.name}</span>
                    {tag.shared ? (
                      <span className="inline-flex items-center gap-1 text-xs text-fg-subtle" title={tag.mine ? "Shared with the team" : `Shared by ${tag.owner ?? "a teammate"}`}>
                        <Users className="size-3" /> {tag.mine ? "Team" : (tag.owner ?? "Team")}
                      </span>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => { setOpen(false); setManaging(true); }} className="self-start text-xs text-accent hover:underline">
              Manage my tags
            </button>
            {mode === "add" ? (
              <div className="flex flex-col gap-2 border-t border-line pt-2">
                <div className="flex gap-2">
                  <Input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} placeholder="New tag" aria-label="New tag name" onKeyDown={(event) => event.key === "Enter" && name.trim() && void make()} />
                  <Button size="sm" variant="primary" disabled={!name.trim()} onClick={() => void make()} aria-label="Make the tag">
                    <Plus />
                  </Button>
                </div>
                <label className="flex items-center justify-between gap-3 text-sm text-fg">
                  <span>
                    Share with the team
                    <span className="block text-xs text-fg-muted">Otherwise only you see it.</span>
                  </span>
                  <Switch label="Share with the team" checked={shared} onChange={setShared} />
                </label>
              </div>
            ) : null}
          </div>
        </PopoverContent>
      </Popover>
      {dialog}
      {managing ? <TagManager onClose={() => setManaging(false)} /> : null}
    </>
  );
}
