import { useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { applyTag, previewApply } from "@/shared/api/generated/tags/tags";
import type { TagRead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, toast } from "@/shared/ui";

export interface TagTargets {
  account_ids?: string[];
  prospect_ids?: string[];
}

const plural = (n: number, one: string, many = `${one}s`) => `${formatNumber(n)} ${n === 1 ? one : many}`;

/** Putting a tag on accounts and people. If some people at those accounts were taken off the tag before, it asks once: add everyone, or leave them out. */
export function useApplyTag(onDone?: () => void): { apply: (tag: TagRead, targets: TagTargets) => Promise<void>; dialog: ReactNode } {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState<{ tag: TagRead; targets: TagTargets; excluded: number } | null>(null);

  const run = async (tag: TagRead, targets: TagTargets, includeExcluded: boolean) => {
    try {
      const result = await applyTag(tag.id, { account_ids: targets.account_ids ?? [], prospect_ids: targets.prospect_ids ?? [], include_excluded: includeExcluded });
      toast.success(result.added ? `Tagged ${plural(result.added, "record")} with ${tag.name}` : `Already tagged ${tag.name}`);
      void queryClient.invalidateQueries({ queryKey: ["tags-on"] });
      void queryClient.invalidateQueries({ queryKey: ["tags"] });
      onDone?.();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The tag wasn't added");
    }
  };

  const apply = async (tag: TagRead, targets: TagTargets) => {
    if (targets.account_ids?.length) {
      try {
        const ask = await previewApply(tag.id, { account_ids: targets.account_ids, prospect_ids: [] });
        if (ask.people_excluded > 0) return setAsking({ tag, targets, excluded: ask.people_excluded });
      } catch (error) {
        return void toast.error(isApiError(error) ? error.message : "Couldn't check the tag");
      }
    }
    await run(tag, targets, false);
  };

  const close = () => setAsking(null);
  const dialog = asking ? (
    <Dialog
      open
      onOpenChange={(open) => !open && close()}
      title={`Put ${asking.tag.name} back?`}
      description={`${plural(asking.excluded, "person", "people")} at ${asking.targets.account_ids?.length === 1 ? "this account" : "these accounts"} ${asking.excluded === 1 ? "was" : "were"} taken off this tag before.`}
      footer={
        <>
          <Button variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button
            onClick={() => {
              const { tag, targets } = asking;
              close();
              void run(tag, targets, false);
            }}
          >
            Leave them out
          </Button>
          <Button
            variant="primary"
            onClick={() => {
              const { tag, targets } = asking;
              close();
              void run(tag, targets, true);
            }}
          >
            Add to everyone
          </Button>
        </>
      }
    >
      <p className="text-sm text-fg-muted">Add to everyone puts the tag on them again. Leave them out keeps them off it.</p>
    </Dialog>
  ) : null;
  return { apply, dialog };
}
