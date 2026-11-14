import { ChevronDown, Eye, Undo2 } from "lucide-react";
import { useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";

import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { useAuth } from "@/shared/session/auth";
import { useMe } from "@/shared/session/me";
import { Avatar, EmptyState, Input, Popover, PopoverContent, PopoverTrigger, SearchInput, Skeleton, toast } from "@/shared/ui";
import { isAdminRole, isOwner, roleLabel } from "@/shared/session/roles";

/** The one control for seeing the CRM as a teammate: pinned top right on every page for admins, and a session, so it holds as you move around and reload. */
export function ViewAsChip() {
  const { realUser, isImpersonating, impersonatedUser, impersonate, stopImpersonating } = useAuth();
  const { pathname } = useLocation();
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const me = useMe().data;
  // A link to someone's day shows only that day and starts nothing, because a session would flip every tab of this browser to read-only.
  const linkedId = !isImpersonating && pathname === "/my-day" ? params.get("person") : null;
  const canView = isAdminRole(realUser?.role);
  // Active teammates; the server refuses a superadmin unless you're one, so they aren't offered.
  const people = useListTeamMembers({ query: { enabled: canView && (open || Boolean(linkedId)), staleTime: 5 * 60_000 } });
  if (!canView) return null;

  const linked = linkedId && linkedId !== realUser?.id ? people.data?.find((person) => person.id === linkedId) : null;
  // Superadmins monitor the team and aren't asked why; the server requires a reason from everyone else, for the audit log.
  const monitor = isOwner(realUser?.role);
  const explained = monitor || reason.trim().length >= 3;
  const readOnly = isImpersonating || Boolean(linkedId && linkedId !== realUser?.id);
  // Only someone given "change things while viewing as" (Rakesh) can; each change goes in the access log.
  const editing = isImpersonating && me?.view_only === false;
  const needle = query.trim().toLowerCase();
  const matches = (people.data ?? [])
    .filter((person) => person.id !== realUser?.id && person.id !== impersonatedUser?.id && person.role !== "agency" && (!isOwner(person.role) || monitor))
    .filter((person) => !needle || `${person.name ?? ""} ${person.email ?? ""}`.toLowerCase().includes(needle))
    .slice(0, 40);
  const backToMe = () => {
    if (isImpersonating) return stopImpersonating();
    setOpen(false);
    setParams(
      (current) => {
        current.delete("person");
        return current;
      },
      { replace: true },
    );
  };
  const viewing = isImpersonating ? impersonatedUser?.name : linked ? `${linked.name}'s day` : readOnly ? "their day" : "me";

  return (
    <div className="flex h-9 shrink-0 items-center justify-end bg-surface px-2 font-ui md:px-3">
      <div className={cn("inline-flex h-7 max-w-full min-w-0 items-center rounded-full text-xs shadow-pop", isImpersonating ? "bg-ink text-ink-fg" : "border border-line bg-surface-floating text-fg-muted")}>
        <Popover
          open={open}
          onOpenChange={(next) => {
            setOpen(next);
            if (!next) setQuery("");
          }}
        >
          <PopoverTrigger asChild>
            <button type="button" className="inline-flex h-full min-w-0 items-center gap-1.5 rounded-full pr-2 pl-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              <Eye aria-hidden className="size-3.5 shrink-0" />
              {/* A long name gives way first, so "read-only" is always showing. */}
              <span className="flex min-w-0">
                <span className="shrink-0 whitespace-pre">Viewing: </span>
                <strong className={cn("min-w-0 truncate font-semibold", !isImpersonating && "text-fg")}>{viewing}</strong>
                {readOnly ? <span className="shrink-0 whitespace-pre">{editing ? " · can edit" : " · read-only"}</span> : null}
              </span>
              <ChevronDown aria-hidden className="size-3 shrink-0" />
            </button>
          </PopoverTrigger>
          <PopoverContent align="end" className="flex w-[min(20rem,calc(100vw-1rem))] flex-col gap-2 p-2 font-ui">
            {readOnly ? (
              <button type="button" onClick={backToMe} className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm font-medium text-fg hover:bg-surface-overlay [&_svg]:size-4">
                <Undo2 aria-hidden /> Back to me
              </button>
            ) : null}
            <p className="px-2 text-xs text-pretty text-fg-muted">See every page as a teammate for an hour. It's read-only, apart from lookups that change no campaign (Find their LinkedIn, Re-enrich, Validate flagged emails), which are booked to you. Their private Zippy chats and inbox stay private.</p>
            {monitor ? null : <Input aria-label="Why are you viewing as them?" placeholder="Why? (for the audit log)" value={reason} onChange={(event) => setReason(event.target.value)} autoFocus />}
            <SearchInput value={query} onChange={setQuery} aria-label="Find a teammate" placeholder="Find a teammate" autoFocus={monitor} />
            <div className="max-h-72 overflow-y-auto">
              {people.isLoading ? (
                <div className="flex flex-col gap-2 py-2">
                  <Skeleton className="h-9" />
                  <Skeleton className="h-9" />
                </div>
              ) : matches.length === 0 ? (
                <EmptyState title="No teammates match" />
              ) : (
                matches.map((person) => (
                  <button
                    key={person.id}
                    type="button"
                    disabled={pending !== null || !explained}
                    onClick={() => {
                      setPending(person.id);
                      // Reloads the page on success; a refusal says why.
                      impersonate(person.id, reason.trim()).catch((error: unknown) => {
                        setPending(null);
                        toast.error(isApiError(error) ? error.message : "Couldn't start viewing as them");
                      });
                    }}
                    className="flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-left hover:bg-surface-overlay disabled:opacity-60"
                  >
                    <Avatar name={person.name || person.email} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm text-fg">{person.name || person.email}</span>
                      <span className="block text-xs text-fg-muted uppercase">{roleLabel(person.role)}</span>
                    </span>
                    <span className="text-xs text-fg-muted">{pending === person.id ? "Opening…" : "View"}</span>
                  </button>
                ))
              )}
            </div>
          </PopoverContent>
        </Popover>
        {isImpersonating ? (
          <button type="button" onClick={stopImpersonating} className="mr-0.5 h-6 shrink-0 rounded-full bg-ink-fg/15 px-2 font-medium hover:bg-ink-fg/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            Exit
          </button>
        ) : null}
      </div>
    </div>
  );
}
