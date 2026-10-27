import { SearchX } from "lucide-react";
import { Link, useLocation } from "react-router-dom";

import { Button, EmptyState, Page } from "@/shared/ui";

/** Any address the app has no page for: an old bookmark or a mistyped link. */
export default function NotFoundPage() {
  const { pathname } = useLocation();
  return (
    <Page>
      <div className="px-4 py-16 md:px-6">
        <EmptyState
          icon={SearchX}
          title="There's no page here"
          description={`Nothing lives at ${pathname}. It may be an old link; search with ⌘K, or start from My day.`}
          action={
            <Button asChild>
              <Link to="/my-day">Go to My day</Link>
            </Button>
          }
        />
      </div>
    </Page>
  );
}
