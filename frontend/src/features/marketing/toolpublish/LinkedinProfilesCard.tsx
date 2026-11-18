import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetContentLinkedinProfilesQueryKey, useChangeContentLinkedinProfiles, useGetContentLinkedinProfiles } from "@/shared/api/generated/content/content";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useMe } from "@/shared/session/me";
import { Button, Field, Input, toast } from "@/shared/ui";

/** Admins save the company page and each person's own LinkedIn address once, one box per teammate; an approved LinkedIn post's button opens the address of the person it is for, else the company page. Everyone in Marketing reads. The CRM calls LinkedIn never. */
export function LinkedinProfilesCard() {
  const { data: me } = useMe();
  const admin = Boolean(me?.is_admin) && !me?.view_only;
  const saved = useGetContentLinkedinProfiles();
  if (!saved.data) return null;
  const byUser = Object.fromEntries(saved.data.people.map((p) => [p.user_id, p.url]));
  return <Form key={JSON.stringify(saved.data)} admin={admin} company={saved.data.company ?? ""} byUser={byUser} />;
}

function Form({ admin, company, byUser }: { admin: boolean; company: string; byUser: Record<string, string> }) {
  const client = useQueryClient();
  const team = useListTeamMembers();
  const change = useChangeContentLinkedinProfiles();
  const [page, setPage] = useState(company);
  const [urls, setUrls] = useState<Record<string, string>>(byUser);
  const members = team.data ?? [];
  const save = async () => {
    try {
      await change.mutateAsync({ data: { company: page.trim() || null, people: Object.entries(urls).filter(([, url]) => url.trim()).map(([user_id, url]) => ({ user_id, url: url.trim() })) } });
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
        {members.filter((m) => byUser[m.id]).map((m) => (
          <p key={m.id} className="text-sm text-fg-muted">
            {m.name}: {byUser[m.id]}
          </p>
        ))}
      </section>
    );
  }
  return (
    <section aria-label="LinkedIn addresses" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="text-sm font-medium">LinkedIn addresses</h3>
      <p className="text-sm text-fg-muted">An approved LinkedIn post has a button that copies the text and opens the profile of the person it is for. With no address saved for them it opens the company page. The CRM posts nothing.</p>
      <Field label="Company page"><Input value={page} onChange={(event) => setPage(event.target.value)} placeholder="https://www.linkedin.com/company/..." /></Field>
      {members.map((m) => (
        <Field key={m.id} label={`${m.name}'s profile`}>
          <Input value={urls[m.id] ?? ""} onChange={(event) => setUrls({ ...urls, [m.id]: event.target.value })} placeholder="https://www.linkedin.com/in/..." />
        </Field>
      ))}
      <div>
        <Button variant="primary" disabled={change.isPending} onClick={() => void save()}>Save addresses</Button>
      </div>
    </section>
  );
}
