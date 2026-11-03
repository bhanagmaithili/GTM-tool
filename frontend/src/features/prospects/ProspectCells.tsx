import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { AccountRef, PersonRef, PicklistOption, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignProspect } from "@/shared/api/legacy";
import { colorOf, hasFlag, labelOf } from "@/shared/lib/picklists";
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
}

/** A prospect's AE or SDR, reassigned from a picker right in the cell. */
export function ProspectOwnerCell({ prospectId, role, person, team, canAssign, compact = false }: OwnerCellProps) {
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

/** The time where the prospect is now, so reps call during working hours. */
export function LocalTime({ timezone, now = new Date() }: { timezone: string | null; now?: Date }) {
  if (!timezone) return <Dash />;
  let time: string;
  let offset: string;
  let hour: number;
  try {
    time = new Intl.DateTimeFormat(undefined, { timeZone: timezone, hour: "numeric", minute: "2-digit" }).format(now);
    offset = new Intl.DateTimeFormat("en-US", { timeZone: timezone, timeZoneName: "short" }).formatToParts(now).find((part) => part.type === "timeZoneName")?.value ?? "";
    hour = Number(new Intl.DateTimeFormat("en-GB", { timeZone: timezone, hour: "numeric", hourCycle: "h23" }).format(now));
  } catch {
    // Not an IANA zone (an old free-text value): show it as stored.
    return <span className="text-fg-muted">{timezone}</span>;
  }
  // "America/New_York" → "New York": a place reads faster than an offset.
  const place = timezone.split("/").pop()?.replace(/_/g, " ") ?? timezone;
  const working = hour >= 9 && hour < 18;
  return (
    <Tooltip content={`${timezone} (${offset}) · ${working ? "within" : "outside"} working hours`}>
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
        <span aria-hidden className={working ? "size-1.5 rounded-full bg-success" : "size-1.5 rounded-full bg-fg-subtle"} />
        <span className="text-fg tabular-nums">{time}</span>
        <span className="text-xs text-fg-subtle">{place}</span>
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
