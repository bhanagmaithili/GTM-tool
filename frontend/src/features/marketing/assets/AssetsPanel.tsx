import { useQueryClient } from "@tanstack/react-query";
import { Megaphone } from "lucide-react";
import { useState } from "react";

import { getListMarketingAssetsQueryKey, useCreateMarketingAsset, useListMarketingAssets } from "@/shared/api/generated/marketing-assets/marketing-assets";
import { Button, Card, CardHeader, EmptyState, Field, Input, Select, Skeleton, toast } from "@/shared/ui";
import { AssetLink } from "./AssetLink";
import { AssetMetrics } from "./AssetMetrics";

/** The pieces marketing puts out (posts, newsletters, community cards, share kits), each with a tracked link. Marketing roles and admins; anyone else sees nothing. */
export function AssetsPanel() {
  const query = useListMarketingAssets(undefined, { query: { retry: false } });
  const create = useCreateMarketingAsset();
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("post");
  const [url, setUrl] = useState("");

  if (query.isError) return null; // the server refuses other roles (403): no card, not an error
  const kinds = query.data?.kinds ?? [];
  const items = query.data?.items ?? [];

  const save = async () => {
    try {
      await create.mutateAsync({ data: { title, kind, url: url.trim() || null } });
      await queryClient.invalidateQueries({ queryKey: getListMarketingAssetsQueryKey() });
      setTitle("");
      setUrl("");
      setAdding(false);
    } catch {
      toast.error("Couldn't add the asset. Check the title, kind and address.");
    }
  };

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Megaphone aria-hidden className="size-4 text-fg-muted" /> Assets and tracked links
          </span>
        }
        actions={
          <Button size="sm" variant="ghost" onClick={() => setAdding((on) => !on)}>
            {adding ? "Cancel" : "Add asset"}
          </Button>
        }
      />
      {adding ? (
        <form
          className="grid gap-3 border-b border-line-subtle px-4 py-3 md:grid-cols-[2fr_1fr_2fr_auto] md:items-end"
          onSubmit={(event) => {
            event.preventDefault();
            if (title.trim()) void save();
          }}
        >
          <Field label="Title">
            <Input value={title} onChange={(event) => setTitle(event.target.value)} />
          </Field>
          <Field label="Kind">
            <Select value={kind} onChange={(event) => setKind(event.target.value)}>
              {kinds.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Address (once it is live)">
            <Input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" />
          </Field>
          <Button type="submit" variant="primary" size="sm" disabled={!title.trim() || create.isPending}>
            Save
          </Button>
        </form>
      ) : null}
      {query.isLoading ? (
        <Skeleton className="m-4 h-16" />
      ) : !items.length ? (
        <EmptyState title="No assets yet" description="Add a post, newsletter or community card to get a link that tracks the leads it brings." />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {items.map((asset) => (
            <li key={asset.id} className="flex flex-wrap items-center gap-2 px-4 py-2 text-sm">
              <span className="min-w-0 flex-1 truncate text-fg" title={asset.title}>
                {asset.title}
              </span>
              <span className="text-xs text-fg-muted">{kinds.find((option) => option.value === asset.kind)?.label ?? asset.kind}</span>
              <AssetLink assetId={asset.id} title={asset.title} />
            </li>
          ))}
        </ul>
      )}
      <AssetMetrics />
    </Card>
  );
}
