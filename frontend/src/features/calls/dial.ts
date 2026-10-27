import { ringMobile, sendTestPush, type RingResult } from "@/shared/api/legacyCalls";
import { toast } from "@/shared/ui";

/*
 * Dialling is per rep: the Aircall softphone in the browser (opt-in per
 * browser, the classic toggle), the Beacon app on their phone (a push that
 * opens the dialler), or the phone's own dialler through a tel: link.
 */

const AIRCALL_KEY = "crm.aircall.enabled";
const AIRCALL_EVENT = "crm:aircall:toggle";

export function aircallEnabled(): boolean {
  try {
    return window.localStorage.getItem(AIRCALL_KEY) === "true";
  } catch {
    return false;
  }
}

/** Shows or hides the Aircall softphone on every page (the app root listens for the event). */
export function setAircallEnabled(enabled: boolean) {
  try {
    window.localStorage.setItem(AIRCALL_KEY, String(enabled));
  } catch {
    // Without storage the softphone can't be remembered; the event still applies it now.
  }
  window.dispatchEvent(new Event(AIRCALL_EVENT));
}

/** Dial through the Aircall softphone; false when it isn't switched on or hasn't loaded. */
export function dialAircall(phone: string, name: string): boolean {
  if (!aircallEnabled() || !window.__aircallDial) return false;
  window.__aircallDial(phone, name);
  return true;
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
