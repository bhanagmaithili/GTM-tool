import { Link } from "react-router-dom";

import { SlotRow } from "@/features/marketing/toolpublish/PublishSlotsCard";
import { FRAMER_SLOTS } from "@/features/marketing/toolpublish/labels";
import { useListContentPublishSlots } from "@/shared/api/generated/content/content";
import { useMe } from "@/shared/session/me";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

/** The website (Framer) publish switches, one per collection, for admins. Same switches as Marketing > Publish slots (the same endpoint); all start OFF. Nothing is posted until a slot is on and a piece's owner clicks its button. */
export function FramerSlotsCard() {
  const slots = useListContentPublishSlots();
  const { data: me } = useMe();
  const admin = Boolean(me?.is_admin) && !me?.view_only;
  if (!admin) return null;
  const framer = (slots.data ?? []).filter((slot) => FRAMER_SLOTS.includes(slot.key));
  return (
    <SettingsCard
      title="Framer publishing"
      description="Switch each website collection on or off. A slot starts OFF; while it is off, an approved page is never sent to Framer. When it is on, an approved piece becomes a draft in Framer and a person makes it live there."
      actions={
        <Link to="/marketing/publish-slots">
          <Button size="sm">All publish slots</Button>
        </Link>
      }
    >
      {slots.isLoading ? <Skeleton className="h-24 w-full" /> : null}
      {slots.isError ? <ErrorState title="The publish slots didn't load" action={<Button onClick={() => void slots.refetch()}>Try again</Button>} /> : null}
      {!slots.isLoading && !slots.isError && framer.length === 0 ? <p className="text-sm text-fg-muted">No Framer slot is set up yet.</p> : null}
      <div className="flex flex-col gap-3">
        {framer.map((slot) => (
          <SlotRow key={slot.key} slot={slot} admin />
        ))}
      </div>
    </SettingsCard>
  );
}
