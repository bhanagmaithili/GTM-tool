import type { MyCalling } from "@/shared/api/generated/model";

/** The rep's own Calling line, from what's saved only: an email match an admin hasn't saved still reads as not set up. */
export function callingLine(mine: MyCalling, dockHidden = false): { ready: boolean; text: string } {
  if (!mine.aircall_on) return { ready: false, text: "Aircall is off for this workspace. Calls go by Phone." };
  if (!mine.connected) return { ready: false, text: "Aircall isn't connected for this workspace yet. Ask an admin." };
  if (!mine.set_up) return { ready: false, text: "Aircall: not set up for you. Ask an admin to save your Aircall user and number in Settings > Calling." };
  const where = dockHidden ? "The Aircall phone is hidden on this browser, so Aircall calls ring your Aircall app." : "Aircall calls ring in the Aircall phone at the bottom left of the CRM.";
  return { ready: true, text: `Aircall: connected as ${mine.aircall_user}, number ${mine.aircall_number}. ${where}` };
}
