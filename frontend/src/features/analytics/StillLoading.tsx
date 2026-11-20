import { useEffect, useState } from "react";

import { Button, Skeleton } from "@/shared/ui";

export const SLOW_AFTER_MS = 15_000;

/** The placeholder while a page's numbers load. After 15 seconds it says so, plainly, and offers a retry, instead of grey bars that never explain themselves. */
export function StillLoading({ onRetry, className = "h-96" }: { onRetry: () => void; className?: string }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <div className="flex flex-col gap-3">
      <Skeleton className={className} />
      {slow ? (
        <div role="status" className="flex flex-wrap items-center gap-3 text-sm text-fg-muted">
          <span>Still loading. This is taking longer than usual: the numbers are being worked out.</span>
          <Button size="sm" variant="secondary" onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : null}
    </div>
  );
}
