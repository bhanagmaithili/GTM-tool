import { Eye } from "lucide-react";
import { useState } from "react";

import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { useAuth } from "@/shared/session/auth";
import { Avatar, Button, Dialog, EmptyState, Input, SearchInput, Skeleton, toast } from "@/shared/ui";
import { isOwner, roleLabel } from "@/shared/session/roles";

/** Pick a teammate to see the CRM exactly as they do, read-only. */
export function ViewAsPersonDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { realUser, impersonate } = useAuth();
  const [query, setQuery] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  // Superadmins monitor the team and aren't asked why; everyone else gives a reason for the audit log.
  const monitor = isOwner(realUser?.role);
  const explained = monitor || reason.trim().length >= 3;
  // Active teammates; the server refuses a superadmin unless you're one, so they aren't offered.
  const people = useListTeamMembers({ query: { enabled: open, staleTime: 5 * 60_000 } });
  const needle = query.trim().toLowerCase();
  const matches = (people.data ?? [])
    .filter((person) => person.id !== realUser?.id && person.role !== "agency" && (!isOwner(person.role) || isOwner(realUser?.role)))
    .filter((person) => !needle || `${person.name ?? ""} ${person.email ?? ""}`.toLowerCase().includes(needle))
    .slice(0, 40);

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="View as a teammate"
      description="See their pipeline, meetings and tasks exactly as they do for an hour. It's read-only, and their private Zippy chats and inbox stay private."
    >
      {monitor ? null : (
        <Input aria-label="Why are you viewing as them?" placeholder="Why? (goes in the audit log)" value={reason} onChange={(e) => setReason(e.target.value)} className="mb-2" autoFocus />
      )}
      <SearchInput value={query} onChange={setQuery} placeholder="Search by name or email" autoFocus={monitor} />
      <div className="mt-2 max-h-80 overflow-y-auto">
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
                // Reloads the app on success; a refusal says why.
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
    </Dialog>
  );
}

/** A pinned reminder that you're viewing as a teammate, with a way out. */
export function ViewAsBanner() {
  const { isImpersonating, impersonatedUser, stopImpersonating } = useAuth();
  if (!isImpersonating) return null;
  return (
    <div
      role="status"
      className="fixed top-2 left-1/2 z-[290] inline-flex -translate-x-1/2 items-center gap-2 rounded-full bg-ink py-1 pr-1 pl-3 font-ui text-sm text-ink-fg shadow-pop"
    >
      <Eye aria-hidden className="size-3.5" />
      <span>
        Viewing as <strong className="font-semibold">{impersonatedUser?.name}</strong> · read-only
      </span>
      <Button size="xs" className="rounded-full border-0 bg-ink-fg/15 text-ink-fg shadow-none hover:bg-ink-fg/25" onClick={stopImpersonating}>
        Exit
      </Button>
    </div>
  );
}
