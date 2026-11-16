import { ShieldCheck, Plus } from "lucide-react";
import { useState } from "react";

import { useListClientPermissions } from "@/shared/api/generated/advocacy/advocacy";
import { formatDate } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, Tag } from "@/shared/ui";
import { AdvocacyRules } from "./AdvocacyRules";
import { NewPermissionDialog } from "./NewPermissionDialog";
import { PermissionDetail } from "./PermissionDetail";
import { kindLabel, STATUS } from "./permissions";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "granted", label: "Granted" },
  { value: "requested", label: "Asked" },
  { value: "declined", label: "Declined" },
  { value: "withdrawn", label: "Withdrawn" },
] as const;

/** What each customer has agreed to let us use (a quote, their logo, a case study, a reference), with the sign-off and who changed what. Nothing is sent from here. */
export function PermissionsPage() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("all");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const permissions = useListClientPermissions(filter === "all" ? {} : { status: filter }, { query: { staleTime: 60_000 } });

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ShieldCheck />
          </IconMark>
        }
        title="Customer permissions"
        description="What each customer has agreed to let us use, with the sign-off. A case study waits for its sign-off."
        actions={
          <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
            <Plus /> Record a permission
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        <AdvocacyRules rule="signoff" />
        <Segmented label="Show" options={FILTERS.map((item) => ({ ...item }))} value={filter} onChange={setFilter} className="self-start" />
        {permissions.isLoading ? (
          <Skeleton className="h-48" />
        ) : permissions.error || !permissions.data ? (
          <ErrorState title="Couldn't load the permissions" />
        ) : permissions.data.length === 0 ? (
          <EmptyState title="Nothing recorded" description="Record what a customer has agreed to, or that you asked, with Record a permission." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {permissions.data.map((item) => {
              const status = STATUS[item.status] ?? { label: item.status, color: "gray" as const };
              return (
                <li key={item.id}>
                  <button type="button" onClick={() => setOpen(item.id)} className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{item.account.name}</span>
                      <Tag color="gray">{kindLabel(item.kind)}</Tag>
                      <Tag color={status.color}>{status.label}</Tag>
                    </span>
                    <span className="text-sm text-fg-muted">
                      {item.granted_by_name ? `${item.granted_by_name}${item.granted_by_title ? `, ${item.granted_by_title}` : ""}` : "No one named yet"}
                      {item.expires_on ? ` · ends ${formatDate(item.expires_on)}` : ""}
                      {item.evidence_url ? " · sign-off on file" : " · no sign-off yet"}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {adding ? (
        <NewPermissionDialog
          onClose={() => setAdding(false)}
          onMade={(id) => {
            setAdding(false);
            setOpen(id);
          }}
        />
      ) : null}
      {open ? <PermissionDetail id={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}

export default PermissionsPage;
