import type { MeetingAttendee } from "@/shared/api/generated/model";

/** Their side's email addresses, for a follow-up. */
export function theirEmails(attendees: MeetingAttendee[]): string[] {
  return attendees.filter((person) => !person.internal && person.email).map((person) => person.email as string);
}
