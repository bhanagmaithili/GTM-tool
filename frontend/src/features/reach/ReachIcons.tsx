import { Linkedin, Mail, Phone } from "lucide-react";

import { canLogCall } from "@/features/prospects/access";
import { safeLinkedIn } from "@/features/prospects/links";
import { useMe } from "@/shared/session/me";
import { Tooltip } from "@/shared/ui";
import { useReach } from "./reach";

interface Person {
  id: string;
  name: string;
  email?: string | null;
  phone?: string | null;
  linkedin_url?: string | null;
}

const ICON = "grid size-7 shrink-0 place-items-center rounded text-fg-muted hover:bg-surface-overlay hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

/** Email, Call and LinkedIn for someone in the CRM, the same three wherever a person is listed. */
export function ReachIcons({ person, dealId }: { person: Person; dealId?: string }) {
  const reach = useReach();
  const { data: me } = useMe();
  const linkedin = safeLinkedIn(person.linkedin_url);
  return (
    <span className="flex shrink-0 items-center" onClick={(event) => event.stopPropagation()}>
      {person.email ? (
        <Tooltip content={`Email ${person.email}`}>
          <button type="button" aria-label={`Email ${person.name}`} className={ICON} onClick={() => reach.email({ prospectId: person.id, name: person.name, dealId })}>
            <Mail aria-hidden className="size-3.5" />
          </button>
        </Tooltip>
      ) : null}
      {person.phone && canLogCall(me, { owner: null, sdr: null }) ? (
        <Tooltip content={`Call ${person.phone}`}>
          <button type="button" aria-label={`Call ${person.name}`} className={ICON} onClick={() => reach.call({ prospectId: person.id, phone: person.phone, dialOnOpen: true })}>
            <Phone aria-hidden className="size-3.5" />
          </button>
        </Tooltip>
      ) : null}
      {linkedin ? (
        <Tooltip content="LinkedIn message">
          <button type="button" aria-label={`LinkedIn message to ${person.name}`} className={ICON} onClick={() => reach.linkedin({ prospectId: person.id, name: person.name, dealId })}>
            <Linkedin aria-hidden className="size-3.5" />
          </button>
        </Tooltip>
      ) : null}
    </span>
  );
}
