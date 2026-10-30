import { useState } from "react";

import { checkIntentNow } from "@/shared/api/generated/intent/intent";
import type { CheckNow } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

/** The "Check intent now" button: one account, out of schedule. Results arrive on the record when the check finishes. */
export function useCheckIntent() {
  const [busy, setBusy] = useState(false);
  const check = async (target: CheckNow) => {
    setBusy(true);
    try {
      await checkIntentNow(target);
      toast.success("Checking intent", { description: "It starts within a minute. Results show on this record when it finishes." });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the check");
    } finally {
      setBusy(false);
    }
  };
  return { busy, check };
}
