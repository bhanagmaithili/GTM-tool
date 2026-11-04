import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { AccountRef, PersonRef, PicklistOption, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignProspect } from "@/shared/api/legacy";
import { cn } from "@/shared/lib/cn";
import { colorOf, hasFlag, labelOf } from "@/shared/lib/picklists";
import { theirClock } from "@/shared/lib/zones";
import { Person, PersonPicker, Popover, PopoverContent, PopoverTrigger, Tag, toast, Tooltip } from "@/shared/ui";
import { originTag } from "./originTag";
import { useRefreshProspects } from "./useRefreshProspects";

export function Dash() {
  return <span className="text-fg-subtle">—</span>;
}

/** A picklist value as a tag, in the colour the workspace gave it. */
export function OptionTag({ options, value, dot = false, className }: { options: PicklistOption[] | undefined; value: string | null | undefined; dot?: boolean; className?: string }) {
  if (!value) return <Dash />;
  return (
    <Tag color={colorOf(options, value)} dot={dot} className={className}>
      {labelOf(options, value)}
    </Tag>
  );
}

interface OwnerCellProps {
  prospectId: string;
  role: "ae" | "sdr";
  person: PersonRef | null;
  team: TeamMember[] | undefined;
  canAssign: boolean;
  /** In a list row, an empty slot stays blank until the row is hovered. */
  compact?: boolean;
  /** At an account: its owners are the prospect's (Rakesh, 4 Nov), so they're shown, and changed on the account. */
  fromAccount?: boolean;
}

export const OWNERS_FROM_ACCOUNT = "Owners come from the account; change them there.";

/** A prospect's AE or SDR, reassigned from a picker right in the cell. */
export function ProspectOwnerCell({ prospectId, role, person, team, canAssign, compact = false, fromAccount = false }: OwnerCellProps) {
  const refresh = useRefreshProspects();
  const [open, setOpen] = useState(false);
  const assign = useMutation({
    mutationFn: (userId: string | null) => assignProspect(prospectId, role, userId),
    onSuccess: () => {
      toast.success(role === "ae" ? "AE updated" : "SDR updated; their outreach starts fresh with the new SDR");
      refresh(prospectId);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the owner"),
  });
  if (fromAccount)
    return (
      <Tooltip content={OWNERS_FROM_ACCOUNT}>
        <span className="inline-flex min-w-0">{compact && !person ? <Dash /> : <Person name={person?.name} />}</span>
      </Tooltip>
    );
  if (!canAssign) return compact && !person ? <Dash /> : <Person name={person?.name} />;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={`Change ${role === "ae" ? "AE" : "SDR"}`}
          disabled={assign.isPending}
          className="group/cell -mx-1.5 flex min-h-7 max-w-full min-w-0 items-center rounded-md px-1.5 py-1 hover:bg-surface-overlay disabled:opacity-60"
        >
          {compact && !person && !assign.isPending ? (
            <span className="text-fg-subtle opacity-0 group-hover/row:opacity-100 group-focus-visible/cell:opacity-100">Assign</span>
          ) : (
            <Person name={assign.isPending ? "Saving…" : person?.name} />
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-60">
        <PersonPicker
          people={team}
          preferRole={role}
          currentId={person?.id}
          onPick={(userId) => {
            setOpen(false);
            if (userId !== (person?.id ?? null)) assign.mutate(userId);
          }}
        />
      </PopoverContent>
    </Popover>
  );
}

/** The prospect's status; a click opens the status dialog when you may change it. */
export function ProspectStatusCell({ status, options, onEdit }: { status: string | null; options: PicklistOption[] | undefined; onEdit?: () => void }) {
  const tag = status ? (
    <OptionTag options={options} value={status} dot />
  ) : (
    <span className="text-fg-subtle opacity-0 group-hover/row:opacity-100 group-focus-visible/cell:opacity-100">Set status</span>
  );
  if (!onEdit) return status ? tag : <Dash />;
  return (
    <button type="button" onClick={onEdit} aria-label="Change status" className="group/cell -mx-1.5 flex min-h-7 items-center rounded-md px-1.5 py-1 hover:bg-surface-overlay">
      {tag}
    </button>
  );
}

const TRUST_LABEL: Record<string, string> = { verified: "Verified", inferred: "Inferred" };
const TRUST_HINT: Record<string, string> = { verified: "Set by a rep, or found with their city", inferred: "Worked out from where they are, their phone or their company's HQ" };

/**
 * The time where the prospect is now, so reps call during working hours, and how sure it is (spec 53.6). A zone that's only a
 * default guess shows "Time zone unknown" with no clock, and is never called in or after their hours. It never blocks a call.
 */
export function LocalTime({ timezone, source, now = new Date() }: { timezone: string | null; source?: string | null; now?: Date }) {
  if (!timezone) return <Dash />;
  if (source === "fallback") {
    return (
      <Tooltip content={`Only a default guess (${timezone}). Set their time zone to show their time.`}>
        <span className="whitespace-nowrap text-fg-muted" data-tour="local-time-unknown">
          Time zone unknown
        </span>
      </Tooltip>
    );
  }
  const clock = theirClock(timezone, now, false);
  // Not an IANA zone (an old free-text value): show it as stored.
  if (!clock) return <span className="text-fg-muted">{timezone}</span>;
  const trust = source ? TRUST_LABEL[source] : undefined;
  return (
    <Tooltip content={`${timezone} · ${clock.afterHours ? "outside" : "within"} 08:00 to 17:30 there${source && TRUST_HINT[source] ? ` · ${TRUST_HINT[source]}` : ""}`}>
      <span className={cn("whitespace-nowrap tabular-nums", clock.afterHours ? "text-warning" : "text-fg")} data-tour="local-time">
        {clock.time}, {clock.region}
        {trust ? <span className="ml-1 text-[11px] text-fg-subtle">· {trust}</span> : null}
      </span>
    </Tooltip>
  );
}

interface AccountCellProps {
  account: AccountRef | null;
  mismatch: boolean;
  options: ProspectOptions | undefined;
  href: (accountId: string) => string;
  /** In a tight table: the status is a dot with its name in the tooltip, so the account keeps its name. */
  compact?: boolean;
}

/** The prospect's account, flagged when it's parked or the email doesn't match it. */
export function AccountCell({ account, mismatch, options, href, compact = false }: AccountCellProps) {
  if (!account) return <span className="text-fg-subtle">No account</span>;
  const flagged = hasFlag(options?.account_statuses, account.status, "requires_reason");
  const parks = hasFlag(options?.account_statuses, account.status, "parks");
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <Link to={href(account.id)} className="truncate text-fg hover:underline">
        {account.name}
      </Link>
      {flagged ? (
        <Tooltip content={`${compact ? `${labelOf(options?.account_statuses, account.status)}: ` : ""}${parks ? "This account is parked, so its prospects are out of the queue" : "The account asked to be contacted later"}`}>
          <span className="shrink-0">
            {compact ? <span role="img" aria-label={labelOf(options?.account_statuses, account.status) ?? "Account status"} className="block size-1.5 rounded-full bg-warning" /> : <OptionTag options={options?.account_statuses} value={account.status} />}
          </span>
        </Tooltip>
      ) : null}
      {mismatch ? (
        <Tooltip content="The email's domain isn't one of the account's domains. Check the prospect is on the right account.">
          <span className="shrink-0">
            <Tag color="amber">Check mapping</Tag>
          </span>
        </Tooltip>
      ) : null}
    </span>
  );
}

/** "Event: Technavik 2.0" or "Marketing: Google Ads", on a row and a prospect's page. */
export function OriginTag({ prospect, channelName }: { prospect: Parameters<typeof originTag>[0]; channelName?: (value: string | null | undefined) => string }) {
  const tag = originTag(prospect, channelName ?? (() => ""));
  return tag ? (
    <Tag color="green" title={tag} className="mt-0.5 block max-w-52 truncate">
      {tag}
    </Tag>
  ) : null;
}
