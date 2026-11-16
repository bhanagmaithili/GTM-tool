import { Link2 } from "lucide-react";

import { useMakeTrackedLink } from "@/shared/api/generated/marketing-assets/marketing-assets";
import { Button, toast } from "@/shared/ui";

/** Copies the asset's tracked link (its address with utm_source, utm_medium, utm_campaign and utm_content). Asking twice gives the same link. */
export function AssetLink({ assetId, title }: { assetId: string; title: string }) {
  const make = useMakeTrackedLink();

  const copy = async () => {
    try {
      const made = await make.mutateAsync({ assetId });
      if (!made.link) {
        toast.error(made.reason ?? "Add the asset's address first.");
        return;
      }
      await navigator.clipboard.writeText(made.link);
      toast.success("Tracked link copied");
    } catch {
      toast.error("Couldn't make the tracked link. Try again.");
    }
  };

  return (
    <Button size="sm" variant="ghost" onClick={() => void copy()} disabled={make.isPending} aria-label={`Copy tracked link for ${title}`}>
      <Link2 /> Copy tracked link
    </Button>
  );
}
