import type { MeetingAttendee } from "@/shared/api/generated/model";

/** Their side's email addresses, for a follow-up. */
export function theirEmails(attendees: MeetingAttendee[]): string[] {
  return attendees.filter((person) => !person.internal && person.email).map((person) => person.email as string);
}

/** A Gmail draft in the rep's own mailbox: to, subject and body filled in, nothing sent. */
export function gmailDraft({ to, subject, body }: { to: string[]; subject: string; body?: string | null }): string {
  const params = new URLSearchParams({ view: "cm", fs: "1", to: to.join(","), su: subject });
  if (body) params.set("body", body.slice(0, 6000));
  return `https://mail.google.com/mail/?${params.toString()}`;
}
