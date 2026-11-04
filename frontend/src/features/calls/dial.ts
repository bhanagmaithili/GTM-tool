import { ringMobile, sendTestPush, type RingResult } from "@/shared/api/legacyCalls";
import { toast } from "@/shared/ui";
import { dock, type DockHandle } from "./dock/bridge";

/*
 * Dialling: the calling rules pick Phone (the Beacon app on the rep's phone, or the device's dialler through a tel: link) or
 * Aircall. Aircall calls ring in the Aircall phone docked in the CRM (brought back 4 Nov); with no dock, or while the rep
 * hasn't signed in to it, Aircall rings their Aircall app instead.
 */

/** How long the Call button waits for the rep to sign in to the docked phone before ringing their Aircall app instead. */
const SIGN_IN_WAIT_MS = 8000;

/** The docked Aircall phone, open and signed in, or null when there's none or the rep didn't sign in in time. */
export async function readyDock(): Promise<DockHandle | null> {
  const handle = dock();
  if (!handle) return null;
  handle.open();
  if (handle.signedIn()) return handle;
  toast.info("Sign in to Aircall in the phone at the bottom left", { description: "The call starts there once you're in." });
  return (await handle.whenSignedIn(SIGN_IN_WAIT_MS)) ? handle : null;
}

function describeRing(result: RingResult, automatic: boolean): void {
  // Ringing on every call is a setting; when the workspace has no push set up, say so only when asked.
  if (automatic && result.configured === 0) return;
  if (result.sent > 0) {
    toast.success(`Ringing your phone (${result.sent} device${result.sent === 1 ? "" : "s"})`, {
      description: "Nothing on the phone? Check Beacon's notifications and Focus mode there.",
    });
  } else if (result.configured === 0) {
    toast.warning("Phone notifications aren't set up for this workspace yet");
  } else if (result.total === 0) {
    toast.info("Your phone isn't registered yet", { description: "Turn on notifications in the Beacon app on your phone, then try again." });
  } else {
    toast.warning("Your phone didn't accept the call notification", { description: "Turn notifications back on in the Beacon app." });
  }
}

/** Push the number to the rep's phone so it rings there, with an explanation when it can't. */
export async function ringMyPhone(prospectId: string, phone: string, automatic = false) {
  try {
    describeRing(await ringMobile(prospectId, phone), automatic);
  } catch {
    if (!automatic) toast.info("Couldn't reach your phone", { description: "Dial from here or from the phone instead." });
  }
}

/** A test ping before a call block, so a broken phone setup shows up before the first dial. */
export async function testMyPhone() {
  try {
    describeRing(await sendTestPush(), false);
  } catch {
    toast.error("The test notification didn't send");
  }
}

/** Digits only, for wa.me links. */
export function whatsappHref(phone: string): string | null {
  const digits = phone.replace(/\D/g, "");
  return digits.length >= 7 ? `https://wa.me/${digits}` : null;
}
