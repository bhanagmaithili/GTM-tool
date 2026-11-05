import type { ColumnDef } from "@tanstack/react-table";
import { keepPreviousData, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { ListSignalTriageWhich, TriageRow } from "@/shared/api/generated/model";
import { dismissSignalTriage, getListSignalTriageQueryKey, useListSignalTriage } from "@/shared/api/generated/watchtower/watchtower";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, DataTable, EmptyState, Pagination, Segmented, Tag, Toolbar, toast } from "@/shared/ui";
import { addAsAccount } from "./addAsAccount";
import { AssignSignal, NudgeOwners } from "./SignalAssign";

const PAGE = 50;
// Why a row waits: only an active AE takes a signal off Unmatched (Rakesh, 5 Nov).
const OWNER_STATE: Record<NonNullable<TriageRow["owner_state"]>, string> = {
  not_in_crm: "Not in the CRM",
  no_owner: "No owner",
  no_ae: "No AE",
  ae_left: "AE has left",
  has_ae: "Has an AE, being sent",
  partner_ae: "Partnerships only, going to its partner AE",
};
const EMPTY: Record<ListSignalTriageWhich, { title: string; description: string }> = {
  candidate: { title: "No new account candidates", description: "People Signado hears from, at companies nobody's watching yet, show up here. They never go to research by themselves." },
  unmatched: { title: "Nothing unmatched", description: "Sales Navigator alerts at an account with no AE, or a company we don't have, wait here. Ones at an account with an AE go straight to its AE and SDR, and ones only Partnerships works to its partner AE." },
  sent: { title: "Nothing sent this week", description: "Signals at accounts with an AE show here for 7 days, so you can nudge them." },
};

function webUrl(value: string | null | undefined): string | null {
  return value && /^https?:\/\//i.test(value) ? value : null;
}

/** What Signado and Sales Navigator saw that isn't tied to a watched company yet, for Annie to assign, and what she assigned this week, to nudge. */
export function SignalsTab() {
  const queryClient = useQueryClient();
  const [which, setWhich] = useState<ListSignalTriageWhich>("candidate");
  const [offset, setOffset] = useState(0);
  const query = useListSignalTriage({ which, limit: PAGE, offset }, { query: { placeholderData: keepPreviousData, refetchInterval: 60_000 } });
  const [adding, setAdding] = useState<string | null>(null);
  const dismiss = async (id: string) => {
    try {
      await dismissSignalTriage(id);
      await queryClient.invalidateQueries({ queryKey: getListSignalTriageQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't dismiss that");
    }
  };
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListSignalTriageQueryKey() });
  const add = async (row: TriageRow) => {
    setAdding(row.id);
    try {
      const done = await addAsAccount(row);
      toast.success(`${done.account_name} is an account now, with ${done.moved === 1 ? "its signal" : `${done.moved} signals`} on it`);
      await queryClient.invalidateQueries({ queryKey: getListSignalTriageQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't add that account");
    } finally {
      setAdding(null);
    }
  };
  const columns: ColumnDef<TriageRow, unknown>[] = [
    {
      id: "person",
      header: "Person",
      meta: { sticky: true, className: "min-w-44" },
      cell: ({ row: { original: row } }) => (
        <div className="min-w-0">
          {webUrl(row.person_url) ? (
            <a href={webUrl(row.person_url) as string} target="_blank" rel="noreferrer noopener" className="font-medium text-fg hover:underline">
              {row.person ?? "On LinkedIn"}
            </a>
          ) : (
            <span className="font-medium text-fg">{row.person ?? "No person named"}</span>
          )}
          {row.title ? <p className="truncate text-xs text-fg-muted">{row.title}</p> : null}
        </div>
      ),
    },
    {
      id: "company",
      header: "Company",
      cell: ({ row: { original: row } }) => (
        <span className="flex max-w-48 flex-col">
          <span className="truncate">{row.account_name ?? row.company_name ?? "Not named"}</span>
          {row.domain ? <span className="truncate text-xs text-fg-muted">{row.domain}</span> : null}
          {which !== "sent" ? (
            <span className="text-xs text-fg-muted">
              {[OWNER_STATE[row.owner_state ?? (row.company_id ? "no_owner" : "not_in_crm")], row.sdr_left ? "SDR has left" : null].filter(Boolean).join(" · ")}
            </span>
          ) : null}
        </span>
      ),
    },
    {
      id: "owners",
      header: which === "sent" ? "Sent to" : "Suggested",
      cell: ({ row: { original: row } }) => {
        const [ae, sdr] = which === "sent" ? [row.ae, row.sdr] : [row.suggested_ae, row.suggested_sdr];
        return (
          <span className="flex flex-col text-xs whitespace-nowrap">
            <span>AE: {ae?.name ?? "None"}</span>
            <span className="text-fg-muted">
              SDR: {sdr?.name ?? "None"}
              {which !== "sent" && row.sdr && sdr?.id === row.sdr.id ? " (the account's)" : ""}
            </span>
          </span>
        );
      },
    },
    {
      id: "what",
      header: "What happened",
      cell: ({ row: { original: row } }) => (
        <span className="block max-w-96 min-w-52 whitespace-normal">
          {row.type ? <Tag className="mr-1.5">{row.type.replace(/_/g, " ")}</Tag> : null}
          <span className="line-clamp-2 break-words">{row.detail}</span>
          {webUrl(row.source_url) ? (
            <a href={webUrl(row.source_url) as string} target="_blank" rel="noreferrer noopener" className="text-xs text-accent hover:underline">
              See it
            </a>
          ) : null}
        </span>
      ),
    },
    { id: "source", header: "Heard through", cell: ({ row: { original: row } }) => <span className="block max-w-40 truncate">{row.source === "signado" ? `Signado${row.monitor ? `: ${row.monitor}` : ""}` : "Sales Navigator"}</span> },
    { id: "when", header: "When", cell: ({ row }) => <span className="whitespace-nowrap text-fg-muted">{formatRelative(row.original.created_at)}</span> },
    {
      id: "actions",
      header: "",
      cell: ({ row }) => (
        <span className="flex items-center justify-end gap-1">
          {which === "sent" ? (
            <NudgeOwners row={row.original} tour={`signals-nudge-${row.index}`} />
          ) : (
            <AssignSignal key={`${which}-${row.original.id}`} row={row.original} tour={`signals-assign-${row.index}`} onDone={refresh} />
          )}
          {which === "candidate" ? (
            <Button size="sm" variant="secondary" loading={adding === row.original.id} disabled={adding !== null} onClick={() => void add(row.original)} data-tour={`signals-add-${row.index}`}>
              Add as account
            </Button>
          ) : null}
          {which !== "sent" ? (
            <Button size="sm" variant="ghost" onClick={() => void dismiss(row.original.id)}>
              Dismiss
            </Button>
          ) : null}
        </span>
      ),
    },
  ];
  const counted = query.data;
  return (
    <>
      <Toolbar>
        <Segmented
          label="Which signals"
          value={which}
          onChange={(next) => {
            setWhich(next);
            setOffset(0);
          }}
          options={[
            { value: "candidate", label: counted ? `New account candidates (${counted.candidates})` : "New account candidates" },
            { value: "unmatched", label: counted ? `Unmatched (${counted.unmatched})` : "Unmatched" },
            { value: "sent", label: counted ? `Sent to owners (${counted.sent ?? 0})` : "Sent to owners" },
          ]}
        />
      </Toolbar>
      <DataTable<TriageRow>
        className="flex-1"
        columns={columns}
        rows={query.data?.items}
        getRowId={(row) => row.id}
        isLoading={query.isLoading}
        error={query.error}
        onRetry={() => query.refetch()}
        empty={<EmptyState title={EMPTY[which].title} description={EMPTY[which].description} />}
      />
      <Pagination total={query.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
    </>
  );
}
