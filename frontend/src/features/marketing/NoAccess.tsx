import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

import { ApiError } from "@/shared/api/http";
import { ErrorState } from "@/shared/ui";

/** The server said 403: this person may not open the page (not that something broke). */
export const isForbidden = (error: unknown): boolean => error instanceof ApiError && error.status === 403;

/** "You do not have access to this page" with a Back link. Shared by the Workflows, Content and Connections pages. */
export function NoAccess({ back = "/marketing" }: { back?: string }) {
  return (
    <ErrorState
      title="You do not have access to this page"
      description="Ask a marketing admin if you need it."
      action={
        <Link to={back} className="inline-flex items-center gap-1 text-sm font-medium hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <ArrowLeft className="size-3.5" /> Back
        </Link>
      }
    />
  );
}

/** A failed load: the no-access message for a 403, otherwise the page's own plain line. */
export function LoadFailed({ error, title }: { error: unknown; title: string }) {
  return isForbidden(error) ? <NoAccess /> : <ErrorState title={title} />;
}
