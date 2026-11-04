import { useState } from "react";

import type { ProspectListItem, TeamMember } from "@/shared/api/generated/model";
import { Avatar, Popover, PopoverContent, PopoverTrigger, Tooltip } from "@/shared/ui";
import { OWNERS_FROM_ACCOUNT, ProspectOwnerCell } from "./ProspectCells";

function Slot({ prospect: p, role, team, canAssign }: { prospect: ProspectListItem; role: "ae" | "sdr"; team: TeamMember[] | undefined; canAssign: boolean }) {
  const [open, setOpen] = useState(false);
  const person = role === "ae" ? p.owner : p.sdr;
  const slot = role === "ae" ? "AE" : "SDR";
  const face = person ? <Avatar name={person.name} size="sm" /> : <span className="flex size-5 items-center justify-center rounded-full border border-dashed border-line text-[10px] text-fg-subtle">?</span>;
  const tip = p.account ? `${slot}: ${person?.name ?? "nobody"}. ${OWNERS_FROM_ACCOUNT}` : `${slot}: ${person?.name ?? "nobody"}`;
  if (!canAssign || p.account) {
    return (
      <Tooltip content={tip}>
        <span>{face}</span>
      </Tooltip>
    );
  }
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip content={tip}>
        <PopoverTrigger asChild>
          <button type="button" aria-label={`Change ${slot}`} className="rounded-full focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={(event) => event.stopPropagation()}>
            {face}
          </button>
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent className="w-60" onClick={(event) => event.stopPropagation()}>
        <ProspectOwnerCell prospectId={p.id} role={role} person={person} team={team} canAssign />
      </PopoverContent>
    </Popover>
  );
}

/** SDR and AE as two small faces, the way the Accounts list shows them. Admins change them from here. */
export function ProspectTeamCell({ prospect, team, canAssign }: { prospect: ProspectListItem; team: TeamMember[] | undefined; canAssign: boolean }) {
  return (
    <span className="flex items-center gap-1">
      <Slot prospect={prospect} role="sdr" team={team} canAssign={canAssign} />
      <Slot prospect={prospect} role="ae" team={team} canAssign={canAssign} />
      {!prospect.owner && !prospect.sdr ? <span className="ml-1 text-xs whitespace-nowrap text-warning">No owner</span> : null}
    </span>
  );
}
