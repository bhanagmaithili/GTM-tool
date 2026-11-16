import { formatDate } from "@/shared/lib/format";
import { humanise } from "../logistics/shared";

const LABEL: Record<string, string> = {
  nominated: "Nominated",
  approved_by_head_of_sales: "Approved by Head of Sales",
  approved_by_rakesh: "Approved: Marketing to arrange",
  arranged: "Arranged",
  confirmed_attending: "Confirmed attending",
  declined: "Declined",
};

/** A state's words; one this screen has no label for (a newer state) is made readable, never blank. */
export const passStateLabel = (state: string | null | undefined): string => (state ? LABEL[state] ?? humanise(state) : "Unknown state");

/** One history line: "Declined by Mia, Nov 10, 2026". A missing person reads "the system" for the first line of a pass the server made, otherwise "someone". */
export const historyLine = (line: { state?: string | null; actor?: { name?: string | null } | null; at?: string | null }): string =>
  `${passStateLabel(line.state)} by ${line.actor ? line.actor.name?.trim() || "someone" : "the system"}, ${formatDate(line.at)}`;
