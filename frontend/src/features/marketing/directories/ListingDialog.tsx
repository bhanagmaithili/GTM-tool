import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListDirectoryListingsQueryKey, useChangeDirectoryListing, useCreateDirectoryListing } from "@/shared/api/generated/directories/directories";
import type { DirectoryListing, TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { isWebLink, SIDES, STATUSES } from "./listings";

type Side = (typeof SIDES)[number]["value"];

/** Add a directory, or change one. Posted is not offered here: Mark as posted needs the address and posts the content piece with it. */
export function ListingDialog({ listing, team, meId, onClose }: { listing?: DirectoryListing; team: TeamMember[] | undefined; meId: string | undefined; onClose: () => void }) {
  const queryClient = useQueryClient();
  const create = useCreateDirectoryListing();
  const change = useChangeDirectoryListing();
  const [name, setName] = useState(listing?.name ?? "");
  const [listingUrl, setListingUrl] = useState(listing?.listing_url ?? "");
  const [destination, setDestination] = useState(listing?.destination_url ?? "");
  const [side, setSide] = useState<Side>((listing?.side as Side) ?? "marketing");
  const [owner, setOwner] = useState(listing?.owner?.id ?? meId ?? "");
  const [status, setStatus] = useState(listing?.status ?? "not_listed");
  const [notes, setNotes] = useState(listing?.notes ?? "");
  const [tried, setTried] = useState(false);
  const problem = !name.trim() ? "Give the directory a name" : listingUrl.trim() && !isWebLink(listingUrl) ? "The listing address must be a web link" : destination.trim() && !isWebLink(destination) ? "Our page must be a web link" : null;
  const pending = create.isPending || change.isPending;

  const save = async () => {
    setTried(true);
    if (problem) return;
    const fields = { name: name.trim(), listing_url: listingUrl.trim(), destination_url: destination.trim(), side, owner_id: owner || undefined, notes: notes.trim() };
    try {
      if (listing) await change.mutateAsync({ listingId: listing.id, data: { ...fields, ...(status !== "posted" ? { status: status as never } : {}) } });
      else await create.mutateAsync({ data: { ...fields, status: status as never, listing_url: fields.listing_url || undefined, destination_url: fields.destination_url || undefined, notes: fields.notes || undefined } });
      toast.success(listing ? "Saved" : "Directory added");
      void queryClient.invalidateQueries({ queryKey: getListDirectoryListingsQueryKey() });
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !pending && onClose()}
      title={listing ? "Change this directory" : "Add a directory"}
      description="A directory or marketplace where Beacon is, or should be, listed. The CRM lists nothing: a person does, then marks it posted."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={pending} onClick={() => void save()}>
            {listing ? "Save" : "Add the directory"}
          </Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <Field label="Directory name">
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Salesforce AppExchange" autoFocus />
        </Field>
        <Field label="Link to our listing (optional)">
          <Input value={listingUrl} onChange={(event) => setListingUrl(event.target.value)} placeholder="https://" inputMode="url" />
        </Field>
        <Field label="Our page the listing links to (optional; makes the tracked link)">
          <Input value={destination} onChange={(event) => setDestination(event.target.value)} placeholder="https://" inputMode="url" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Side">
            <Select value={side} onChange={(event) => setSide(event.target.value as Side)}>
              {SIDES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Owner">
            <Select value={owner} onChange={(event) => setOwner(event.target.value)}>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.id === meId ? `${person.name} (you)` : person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Status">
            <Select value={status} onChange={(event) => setStatus(event.target.value as typeof status)}>
              {STATUSES.filter((option) => option.value !== "posted" || listing?.status === "posted").map((option) => (
                <option key={option.value} value={option.value} disabled={option.value === "posted"}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Notes (optional)">
          <Textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
