import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { createLibraryItem, deleteLibraryItem, getGetLibraryQueryKey, markLibraryItemUsed, updateLibraryItem, useGetLibrary } from "@/shared/api/generated/library/library";
import type { ItemCreate, ItemFields, LibraryItem } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";
import type { Labels } from "./filters";

/** The library with its categories and stages, and readable labels for both. */
export function useLibrary() {
  const query = useGetLibrary({ query: { staleTime: 60_000 } });
  const data = query.data;
  const labels = useMemo<Labels>(() => {
    const categories = new Map((data?.categories ?? []).map((option) => [option.value, option.label]));
    const stages = new Map((data?.stages ?? []).map((stage) => [stage.id, stage.label]));
    const humanize = (value: string) => value.replace(/_/g, " ").replace(/^\w/, (letter) => letter.toUpperCase());
    return { category: (value) => categories.get(value) ?? humanize(value), stage: (id) => stages.get(id) ?? humanize(id) };
  }, [data]);
  return { query, items: data?.items ?? [], categories: data?.categories ?? [], stages: data?.stages ?? [], labels };
}

const message = (error: unknown) => (isApiError(error) ? error.message : "That didn't work. Try again.");

/** What people do with an item. Every change refreshes the library for everyone looking at it. */
export function useLibraryActions() {
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetLibraryQueryKey() });
  const used = (item: LibraryItem) => void markLibraryItemUsed(item.id).then(refresh, () => undefined);

  return {
    /** Adds or edits; resolves to the saved item, or throws with a message the form shows. */
    save: async (id: string | null, body: ItemCreate | ItemFields): Promise<LibraryItem> => {
      const saved = id ? await updateLibraryItem(id, body as ItemFields) : await createLibraryItem(body as ItemCreate);
      await refresh();
      toast.success(id ? "Saved" : `Added “${saved.title}”`);
      return saved;
    },
    remove: async (item: LibraryItem): Promise<boolean> => {
      try {
        await deleteLibraryItem(item.id);
        await refresh();
        toast.success(`Removed “${item.title}”`);
        return true;
      } catch (error) {
        toast.error(message(error));
        return false;
      }
    },
    pin: async (item: LibraryItem) => {
      try {
        await updateLibraryItem(item.id, { pinned: !item.pinned });
        await refresh();
      } catch (error) {
        toast.error(message(error));
      }
    },
    copy: async (item: LibraryItem) => {
      try {
        await navigator.clipboard.writeText(item.url);
        toast.success(item.internal ? "Link copied. It's internal: keep it inside Beacon." : "Link copied");
        used(item);
      } catch {
        toast.error("Couldn't copy. Open it and copy the link from there.");
      }
    },
    open: (item: LibraryItem) => {
      window.open(item.url, "_blank", "noopener,noreferrer");
      used(item);
    },
    previewed: used,
  };
}
