import { useQuery, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";

import { getTagsOn, removeTag } from "@/shared/api/generated/tags/tags";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { Tag, toast } from "@/shared/ui";
import { TagPicker } from "./TagPicker";

/** The tags on an account or a person, with the way to add one. A person's inherited tag (from their account) is lighter, and its x takes it off just them. */
export function TagsRow({ accountId, prospectId }: { accountId?: string; prospectId?: string }) {
  const queryClient = useQueryClient();
  const id = accountId ?? prospectId ?? "";
  const on = useQuery({
    queryKey: ["tags-on", accountId ?? null, prospectId ?? null],
    queryFn: () => getTagsOn({ account_ids: accountId ? [accountId] : [], prospect_ids: prospectId ? [prospectId] : [] }),
    enabled: Boolean(id),
    staleTime: 30_000,
  });
  const tags = (accountId ? on.data?.accounts[accountId] : prospectId ? on.data?.prospects[prospectId] : undefined) ?? [];
  const off = async (tagId: string, name: string, inherited: boolean) => {
    try {
      await removeTag(tagId, accountId ? { account_ids: [accountId], prospect_ids: [] } : { account_ids: [], prospect_ids: [id] });
      toast.success(inherited ? `Took ${name} off this person only` : `Took ${name} off`);
      void queryClient.invalidateQueries({ queryKey: ["tags-on"] });
      void queryClient.invalidateQueries({ queryKey: ["tags"] });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The tag wasn't taken off");
    }
  };
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5" data-tour="record-tags">
      {tags.map((tag) => (
        <Tag key={tag.tag_id} color={tag.shared ? "teal" : "gray"} className={cn("gap-1", tag.inherited && "opacity-70")}>
          <span title={tag.inherited ? "From the account" : tag.shared ? "Shared with the team" : "Only you see it"}>{tag.name}</span>
          {tag.mine ? (
            <button type="button" aria-label={`Take ${tag.name} off${tag.inherited ? " this person only" : ""}`} onClick={() => void off(tag.tag_id, tag.name, tag.inherited)} className="grid size-3.5 place-items-center rounded hover:bg-surface-overlay">
              <X className="size-3" />
            </button>
          ) : null}
        </Tag>
      ))}
      <TagPicker targets={accountId ? { account_ids: [accountId] } : { prospect_ids: [id] }} hide={tags.map((tag) => tag.tag_id)} label={tags.length ? "Add tag" : "Tag"} />
    </div>
  );
}
