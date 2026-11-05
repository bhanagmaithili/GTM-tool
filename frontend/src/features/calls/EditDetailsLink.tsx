import { ExternalLink } from "lucide-react";

/** Fix a wrong number, email or LinkedIn without losing the call: the prospect's page opens in a new tab, and the call stays here (Rakesh, 5 Nov). */
export function EditDetailsLink({
  prospectId,
  tour,
}: {
  prospectId: string;
  tour?: string;
}) {
  return (
    <a
      href={`/prospects/${prospectId}`}
      target="_blank"
      rel="noreferrer"
      data-tour={tour}
      className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
    >
      Edit details <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}
