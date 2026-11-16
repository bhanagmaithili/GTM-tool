import { Inbox, Sun } from "lucide-react";
import { Link } from "react-router-dom";

import { Button, IconMark, Page, PageHeader } from "@/shared/ui";
import { MarketingMyDayList } from "./myday/MarketingMyDayList";

/** Marketing's My day: one list of what is on this person, grouped by time, with the tag chips and count tiles. */
export function MarketingMyDayPage() {
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Sun />
          </IconMark>
        }
        title="My day"
        description="Leads waiting for Sales to pick up and everything on you, by when it is due."
        actions={
          <Button asChild size="sm" variant="secondary">
            <Link to="/marketing/inbound">
              <Inbox /> Marketing inbound
            </Link>
          </Button>
        }
      />
      <div className="px-4 py-5 md:px-6">
        <MarketingMyDayList tab="my_day" />
        <p className="mt-5 text-sm text-fg-muted">These numbers only look at Sales' work. Marketing doesn't change leads, accounts or deals.</p>
      </div>
    </Page>
  );
}

export { MarketingMyDayList } from "./myday/MarketingMyDayList";
export default MarketingMyDayPage;
