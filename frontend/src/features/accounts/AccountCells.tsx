import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { tierColor as sourcingTierColor } from "@/features/sourcing/runLabels";
import { ZippyMark } from "@/features/zippy/ZippyMark";
import type { AccountListItem, AccountOptions, PersonRef, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignAccount } from "@/shared/api/legacy";
import { formatNumber } from "@/shared/lib/format";
import { FORMER_USER } from "@/shared/lib/owners";
import { Avatar, Person, PersonPicker, Popover, PopoverContent, PopoverTrigger, Tag, Tooltip, toast } from "@/shared/ui";
import { INTENT_LABELS, labelFor, statusColor } from "./labels";
import { useRefreshAccounts } from "./useRefreshAccounts";

const OLD_FIT = "From the old scorer, before the agents. It isn't the qualification rule Sourcing 1 uses.";

/** Sourcing 1's fit where it has run; else the old scorer's word, labelled; else plainly not researched, never a zero. */
export function FitTag({ account }: { account: Pick<AccountListItem, "sourcing_tier" | "sourcing_fit" | "icp_score" | "icp_tier"> }) {
  const { sourcing_tier: tier, sourcing_fit: fit, icp_score: old, icp_tier: oldTier } = account;
  if (tier || fit !== null) {
    return (
      <Tooltip content="Sourcing 1's read, from its research on this account">
        <span>
          <Tag color={sourcingTierColor(tier)}>{[tier ? `Tier ${tier}` : null, fit !== null ? `${fit}/10` : null].filter(Boolean).join(" · ")}</Tag>
        </span>
      </Tooltip>
    );
  }
  if (!old) return <span className="text-xs whitespace-nowrap text-fg-subtle">Not researched</span>;
  return (
    <Tooltip content={`${OLD_FIT} Old score ${old}.`}>
      <span className="text-xs whitespace-nowrap text-fg-muted">Old: {oldTier ?? old}</span>
    </Tooltip>
  );
}

/** One line of words: High, Low or nothing, with the agent's mark when Intent 1 raised an alert. The number and Recotap sit in the tooltip. */
export function IntentCell({ account }: { account: Pick<AccountListItem, "agent_intent_score" | "agent_intent_trend" | "high_intent_title" | "intent" | "intent_score"> }) {
  const { agent_intent_score: score, agent_intent_trend: trend, high_intent_title: alert, intent, intent_score: recotap } = account;
  const lines = [
    score !== null ? `Intent 1: ${score}/10${trend ? ` · ${trend}` : ""}${alert ? ` · ${alert}` : ""}` : "Intent 1 hasn't checked this account",
    intent ? `Recotap, an input: ${INTENT_LABELS[intent].toLowerCase()} · ${recotap}` : null,
  ].filter(Boolean);
  const body =
    score === null ? (
      <span className="text-fg-subtle">—</span>
    ) : (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
        <span className={score >= 6 ? "font-medium text-fg" : "text-fg-muted"}>{score >= 6 ? "High" : "Low"}</span>
        {alert ? (
          <span className="inline-flex items-center gap-1 text-xs text-fg-muted">
            <ZippyMark className="size-3" /> alert
          </span>
        ) : null}
      </span>
    );
  return (
    <Tooltip content={lines.join(" · ")}>
      <span>{body}</span>
    </Tooltip>
  );
}

/** The count links to the people, and fewer than three reads as thin. */
export function PeopleCell({ account, from }: { account: Pick<AccountListItem, "id" | "prospect_count">; from: string }) {
  const count = account.prospect_count;
  return (
    <Link to={`/accounts/${account.id}?tab=prospects`} state={{ from }} className="whitespace-nowrap hover:underline">
      <span className={count ? "text-fg" : "text-fg-subtle"}>{formatNumber(count)}</span>
      {count < 3 ? <span className="text-warning"> · thin</span> : null}
    </Link>
  );
}

function useAssign(accountId: string, role: "ae" | "sdr", marketing: boolean) {
  const refresh = useRefreshAccounts();
  return useMutation({
    mutationFn: (userId: string | null) => assignAccount(accountId, role, userId, marketing ? "marketing" : undefined),
    onSuccess: () => {
      const slot = `${marketing ? "Marketing " : ""}${role === "ae" ? "AE" : "SDR"}`;
      toast.success(role === "ae" ? `${slot} updated` : `${slot} updated; ${marketing ? "its marketing prospects follow" : "the account's prospects follow"}`);
      refresh(accountId);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the owner"),
  });
}

function TeamAvatar({ accountId, role, person, team, canAssign, marketing }: { accountId: string; role: "ae" | "sdr"; person: PersonRef | null; team: TeamMember[] | undefined; canAssign: boolean; marketing: boolean }) {
  const assign = useAssign(accountId, role, marketing);
  const [open, setOpen] = useState(false);
  const slot = role === "ae" ? "AE" : "SDR";
  const face = person ? <Avatar name={person.name} size="sm" /> : <span className="flex size-5 items-center justify-center rounded-full border border-dashed border-line text-[10px] text-fg-subtle">{slot[0]}</span>;
  const tip = `${slot}: ${person?.name ?? "nobody"}`;
  if (!canAssign) {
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
          <button type="button" aria-label={`Change ${slot}`} disabled={assign.isPending} className="rounded-full focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-60">
            {face}
          </button>
        </PopoverTrigger>
      </Tooltip>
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

/** AE and SDR as two small faces, names in the tooltip. Admins change them from here. */
export function TeamCell({ account, team, canAssign, marketing }: { account: Pick<AccountListItem, "id" | "owner" | "sdr">; team: TeamMember[] | undefined; canAssign: boolean; marketing: boolean }) {
  return (
    <span className="flex items-center gap-1">
      <TeamAvatar accountId={account.id} role="ae" person={account.owner} team={team} canAssign={canAssign} marketing={marketing} />
      <TeamAvatar accountId={account.id} role="sdr" person={account.sdr} team={team} canAssign={canAssign} marketing={marketing} />
      {!account.owner && !account.sdr ? <span className="ml-1 text-xs whitespace-nowrap text-warning">No owner</span> : null}
      {/* Someone who's left (spec 45.5): said in words, as initials alone don't say it. */}
      {account.owner?.name === FORMER_USER ? <span className="ml-1 text-xs whitespace-nowrap text-warning">AE: {FORMER_USER}</span> : null}
    </span>
  );
}

interface OwnerCellProps {
  accountId: string;
  role: "ae" | "sdr";
  person: PersonRef | null;
  team: TeamMember[] | undefined;
  canAssign: boolean;
  /** In a list row, an empty slot stays blank until the row is hovered. */
  compact?: boolean;
  /** A shared account's marketing AE or SDR, which only its marketing prospects follow. */
  marketing?: boolean;
}

/** An account's AE or SDR; admins reassign from a picker right in the cell. */
export function OwnerCell({ accountId, role, person, team, canAssign, compact = false, marketing = false }: OwnerCellProps) {
  const [open, setOpen] = useState(false);
  const assign = useAssign(accountId, role, marketing);
  if (!canAssign) return compact && !person ? <span className="text-fg-subtle">—</span> : <Person name={person?.name} />;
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

interface StatusCellProps {
  status: string | null;
  options: AccountOptions | undefined;
  onEdit?: () => void;
}

/** The account's status; a click opens the status dialog when you may change it. */
export function StatusCell({ status, options, onEdit }: StatusCellProps) {
  const tag = status ? (
    <Tag color={statusColor(status)} dot>
      {labelFor(options?.statuses, status)}
    </Tag>
  ) : (
    <span className="text-fg-subtle opacity-0 group-hover/row:opacity-100 group-focus-visible/cell:opacity-100">Set status</span>
  );
  if (!onEdit) return status ? tag : <span className="text-fg-subtle">—</span>;
  return (
    <button type="button" onClick={onEdit} aria-label="Change status" className="group/cell -mx-1.5 flex min-h-7 items-center rounded-md px-1.5 py-1 hover:bg-surface-overlay">
      {tag}
    </button>
  );
}
