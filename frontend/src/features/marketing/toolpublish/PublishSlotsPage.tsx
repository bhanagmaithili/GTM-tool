import { Page, PageHeader } from "@/shared/ui";
import { LinkedinProfilesCard } from "./LinkedinProfilesCard";
import { PublishSlotsCard } from "./PublishSlotsCard";

/** Reached from the tool card on a piece (admins) and from a link; not a menu item. */
export default function PublishSlotsPage() {
  return (
    <Page>
      <PageHeader title="Publish slots" description="Which tools a piece can be sent to, and whether each is on. Keys stay in Settings > Integrations." />
      <PublishSlotsCard />
      <LinkedinProfilesCard />
    </Page>
  );
}
