import { isApiError } from "@/shared/api/http";
import type { SendResult } from "@/shared/api/legacyReports";
import { toast } from "@/shared/ui";
import { describeSend } from "./sent";

/** Run a send and say plainly what happened: who got it, and why anyone didn't. */
export async function reportSend(work: () => Promise<{ send_results?: SendResult[] }>): Promise<void> {
  try {
    const outcome = describeSend((await work()).send_results);
    if (outcome.ok) toast.success(outcome.title);
    else toast.error(outcome.title, { description: outcome.detail });
  } catch (error) {
    toast.error(isApiError(error) ? error.message : "Couldn't send the report");
  }
}
