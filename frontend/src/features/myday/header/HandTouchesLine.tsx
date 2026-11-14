import { Link } from "react-router-dom";

import { formatNumber } from "@/shared/lib/format";

/** WhatsApp, iMessage and Video pitch steps in a campaign you review are drafts on Review & send, not tasks here, so say once how many are waiting there (14 Nov 2026). Nothing when none. */
export function HandTouchesLine({ count }: { count: number }) {
  if (!count) return null;
  return (
    <p className="text-sm text-fg-muted" data-testid="hand-touches-line">
      {formatNumber(count)} {count === 1 ? "touch" : "touches"} waiting on{" "}
      <Link to="/review-send" className="text-accent hover:underline">
        Review &amp; send
      </Link>
    </p>
  );
}
