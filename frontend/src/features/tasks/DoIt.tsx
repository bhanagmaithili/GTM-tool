import { Sparkles } from "lucide-react";

import { useCanLookUp } from "@/shared/session/canLookUp";
import { Button } from "@/shared/ui";

// Suggested tasks whose one click starts a paid lookup.
const RE_ENRICH_ACTIONS = new Set(["re_enrich_contact", "re_enrich_company"]);

/** A suggested task's one click. A suggested re-enrich is a lookup, so it is an admin's to press (15 Nov); a rep is told so. */
export function DoIt({ action, variant, onAccept }: { action: string; variant?: "primary" | "secondary"; onAccept: () => void }) {
  const canLookUp = useCanLookUp();
  if (!canLookUp && RE_ENRICH_ACTIONS.has(action)) return <span className="text-xs text-fg-muted">An admin can look it up.</span>;
  return (
    <Button size="sm" variant={variant} onClick={onAccept}>
      <Sparkles /> Do it
    </Button>
  );
}
