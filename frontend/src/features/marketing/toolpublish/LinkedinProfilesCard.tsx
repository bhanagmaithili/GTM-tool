import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetContentLinkedinProfilesQueryKey, useChangeContentLinkedinProfiles, useGetContentLinkedinProfiles } from "@/shared/api/generated/content/content";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useMe } from "@/shared/session/me";
import { Button, Field, Input, Select, toast } from "@/shared/ui";

type Person = { user_id: string; url: string };

/** Admins save the company page and each founder's own LinkedIn address once; an approved post's button opens the right one. Everyone in Marketing reads. The CRM calls LinkedIn never. */
export function LinkedinProfilesCard() {
  const { data: me } = useMe();
  const admin = Boolean(me?.is_admin) && !me?.view_only;
  const saved = useGetContentLinkedinProfiles();
  if (!saved.data) return null;
  return <Form key={JSON.stringify(saved.data)} admin={admin} company={saved.data.company ?? ""} people={saved.data.people.map((p) => ({ user_id: p.user_id, url: p.url }))} />;
}

function Form({ admin, company, people }: { admin: boolean; company: string; people: Person[] }) {
  const client = useQueryClient();
  const team = useListTeamMembers();
  const change = useChangeContentLinkedinProfiles();
  const [page, setPage] = useState(company);
  const [rows, setRows] = useState<Person[]>(people);
  const name = (id: string) => team.data?.find((m) => m.id === id)?.name ?? "Someone";
  const save = async () => {
    try {
      await change.mutateAsync({ data: { company: page.trim() || null, people: rows.filter((r) => r.user_id && r.url.trim()).map((r) => ({ user_id: r.user_id, url: r.url.trim() })) } });
      toast.success("LinkedIn addresses saved");
      void client.invalidateQueries({ queryKey: getGetContentLinkedinProfilesQueryKey() });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    }
  };
  if (!admin) {
    return (
      <section aria-label="LinkedIn addresses" className="flex flex-col gap-1 rounded-lg border border-line p-3">
        <h3 className="text-sm font-medium">LinkedIn addresses</h3>
        <p className="text-sm text-fg-muted">Company page: {company || "not set"}</p>
        {people.map((p) => (
          <p key={p.user_id} className="text-sm text-fg-muted">
            {name(p.user_id)}: {p.url}
          </p>
        ))}
      </section>
    );
  }
  return (
    <section aria-label="LinkedIn addresses" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="text-sm font-medium">LinkedIn addresses</h3>
      <p className="text-sm text-fg-muted">An approved LinkedIn post has a button that copies the text and opens the profile of the person it is for, else the company page. The CRM posts nothing.</p>
      <Field label="Company page"><Input value={page} onChange={(event) => setPage(event.target.value)} placeholder="https://www.linkedin.com/company/..." /></Field>
      {rows.map((row, index) => (
        <div key={index} className="flex flex-col gap-2 sm:flex-row">
          <Select aria-label={`Person ${index + 1}`} className="sm:w-56" value={row.user_id} onChange={(event) => setRows(rows.map((r, i) => (i === index ? { ...r, user_id: event.target.value } : r)))}>
            <option value="">Pick a person</option>
            {team.data?.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </Select>
          <Input aria-label={`Profile address ${index + 1}`} value={row.url} onChange={(event) => setRows(rows.map((r, i) => (i === index ? { ...r, url: event.target.value } : r)))} placeholder="https://www.linkedin.com/in/..." />
          <Button onClick={() => setRows(rows.filter((_, i) => i !== index))}>Remove</Button>
        </div>
      ))}
      <div className="flex gap-2">
        <Button onClick={() => setRows([...rows, { user_id: "", url: "" }])}>Add a person</Button>
        <Button variant="primary" disabled={change.isPending} onClick={() => void save()}>Save addresses</Button>
      </div>
    </section>
  );
}
