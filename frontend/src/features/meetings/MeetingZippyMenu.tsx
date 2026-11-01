import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { AskZippy } from "@/features/zippy/AskZippy";
import { formatDay } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";

/** Zippy on the meeting. On a deal the Deal Assistant writes the minutes and documents, so Zippy offers to draft them only without one. */
export function MeetingZippyMenu({ meeting: m, options }: { meeting: MeetingDetail; options: MeetingOptions | undefined }) {
  const people = m.attendees.filter((a) => !a.internal).map((a) => [a.name ?? a.email, a.title].filter(Boolean).join(", "));
  const documents = (m.deal ? [] : options?.zippy_documents ?? []).map((document) => ({
    label: document.label,
    request: (document.hint ?? document.label)
      .replace(/\{account\}/g, m.account?.name ?? "the account")
      .replace(/\{date\}/g, m.scheduled_at ? formatDay(m.scheduled_at) : "the meeting date")
      .replace(/\{type\}/g, (labelOf(options?.types, m.type) ?? m.type ?? "").toLowerCase() || "client")
      .replace(/\{attendees\}/g, people.join("; ") || "not recorded"),
  }));
  return <AskZippy page={{ type: "meeting", id: m.id, label: m.title }} documents={documents} />;
}
