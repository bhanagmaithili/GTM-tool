import { useState } from "react";

import { Button } from "@/shared/ui";

/** The first few, then a button for the rest, so one long list doesn't push the others off the page. */
export function useFirstFew<T>(items: T[], first = 5) {
  const [all, setAll] = useState(false);
  const hidden = all ? 0 : Math.max(0, items.length - first);
  const more = hidden ? (
    <Button size="sm" variant="ghost" className="self-start" onClick={() => setAll(true)}>
      Show {hidden} more
    </Button>
  ) : null;
  return { shown: all ? items : items.slice(0, first), more };
}
