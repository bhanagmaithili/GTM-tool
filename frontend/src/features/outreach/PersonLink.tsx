import { Linkedin } from "lucide-react";
import type { MouseEvent } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/shared/lib/cn";
import { Tooltip, TooltipProvider } from "@/shared/ui";
import { safeLinkedIn } from "@/features/prospects/links";
import { publicLinkedIn } from "./publicLinkedIn";
import { personHref } from "@/shared/session/workspaceHref";

const stop = (event: MouseEvent) => event.stopPropagation();

/** The small LinkedIn icon beside a name: a link to their public profile in a new tab, or a muted icon saying there is no address. Nothing at all when the caller doesn't know (undefined). */
export function LinkedInIcon({ url, name }: { url: string | null | undefined; name: string }) {
  if (url === undefined) return null;
  const href = publicLinkedIn(url);
  if (href) {
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`LinkedIn profile of ${name}`} onClick={stop} className="inline-flex align-middle text-fg-muted hover:text-accent">
        <Linkedin aria-hidden className="size-3.5" />
      </a>
    );
  }
  // A stored address that is not a public profile (Sales Navigator, a member id): it is there and it opens, so never "No LinkedIn address".
  const other = safeLinkedIn(url);
  if (other) {
    return (
      <TooltipProvider>
        <Tooltip content="Has a LinkedIn link (not a public profile)">
          <a href={other} target="_blank" rel="noopener noreferrer" aria-label={`LinkedIn link for ${name} (not a public profile)`} onClick={stop} className="inline-flex align-middle text-fg-muted opacity-70 hover:text-accent">
            <Linkedin aria-hidden className="size-3.5" />
          </a>
        </Tooltip>
      </TooltipProvider>
    );
  }
  return (
    <TooltipProvider>
      <Tooltip content={url ? "The saved LinkedIn address isn't a link that opens" : "No LinkedIn address"}>
        <span role="img" aria-disabled="true" aria-label={`No LinkedIn address for ${name}`} onClick={stop} className="inline-flex cursor-not-allowed align-middle text-fg-muted opacity-40">
          <Linkedin aria-hidden className="size-3.5" />
        </span>
      </Tooltip>
    </TooltipProvider>
  );
}

/** A person's name as a link to their page (opens in a new tab), with a small LinkedIn icon beside it when the caller passes `linkedinUrl`. Inside a row that opens on click, neither click also opens the row. */
export function PersonLink({ id, name, className, linkedinUrl }: { id: string | null | undefined; name: string; className?: string; linkedinUrl?: string | null }) {
  const label = id ? (
    <Link to={personHref(id)} target="_blank" rel="noopener noreferrer" className={cn("hover:underline", className)} onClick={stop}>
      {name}
    </Link>
  ) : (
    <span className={className}>{name}</span>
  );
  if (linkedinUrl === undefined) return label;
  return (
    <span className="inline-flex max-w-full items-center gap-1.5">
      {label}
      <LinkedInIcon url={linkedinUrl} name={name} />
    </span>
  );
}
