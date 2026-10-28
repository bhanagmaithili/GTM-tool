import type { MyMailboxes } from "@/shared/api/generated/model";

/** What to tell someone whose email isn't reaching the CRM, or null when it is. */
export function nudgeFor(mine: MyMailboxes | undefined): { title: string; text: string; action: string } | null {
  if (!mine || mine.state === "ok") return null;
  if (mine.state === "none")
    return {
      title: "Connect your Gmail",
      text: "Email reaches the CRM only from connected mailboxes. Until yours is, emails with prospects aren't logged and their replies don't end sequences.",
      action: "Connect Gmail",
    };
  const broken = mine.mailboxes.filter((box) => ["reconnect", "error", "behind"].includes(box.state)).map((box) => box.address);
  return {
    title: `${broken.join(", ") || "Your mailbox"} ${broken.length > 1 ? "aren't" : "isn't"} syncing`,
    text: "New email from it isn't reaching the CRM. Reconnecting usually fixes it.",
    action: "Fix it",
  };
}
