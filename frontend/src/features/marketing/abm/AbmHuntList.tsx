import { useQueryClient } from "@tanstack/react-query";
import { Target } from "lucide-react";
import { useState } from "react";

import { AccountPicker, type PickedAccount } from "@/features/accounts/AccountPicker";
import { exportHuntList, getGetHuntListQueryKey, useApproveAccount, useGetHuntList, useSetAccountTier, useSetExclusion } from "@/shared/api/generated/marketing-abm/marketing-abm";
import type { HuntRow } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { datedFilename, downloadBlob } from "@/shared/lib/csv";
import { formatDay } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Card, CardHeader, EmptyState, Field, Input, Skeleton, Tag, toast } from "@/shared/ui";
import { AbmLog } from "./AbmLog";

/** The Tier 1 hunt list (G-04): the accounts marketing and the owner work until a meeting. Marketing roles and admins; anyone else gets no card. */
export function AbmHuntList() {
  const { data: me } = useMe();
  const query = useGetHuntList({ query: { retry: false } });
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetHuntListQueryKey() });
  const fail = (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't save");
  const setTier = useSetAccountTier({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  const approve = useApproveAccount({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  const exclude = useSetExclusion({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  const [adding, setAdding] = useState(false);
  const [picked, setPicked] = useState<PickedAccount | null>(null);
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  if (query.isError) return null; // the server refuses other roles (403): no card, not an error
  const hunt = query.data;
  const canApprove = me?.role === "marketing_head" || me?.role === "admin" || me?.role === "ceo";

  const add = async () => {
    if (!picked || !reason.trim()) return;
    const made = await setTier.mutateAsync({ accountId: picked.id, data: { tier: "tier_1", reason } }).catch(() => null);
    if (made) {
      toast.success(made.tasks_created ? `Added, with ${made.tasks_created} setup tasks` : "Added");
      setPicked(null);
      setReason("");
      setAdding(false);
    }
  };

  const download = async () => {
    try {
      downloadBlob(datedFilename("tier-1-linkedin"), new Blob(["﻿", await exportHuntList()], { type: "text/csv;charset=utf-8" }));
      void refresh();
    } catch (error) {
      fail(error);
    }
  };

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Target aria-hidden className="size-4 text-fg-muted" /> Tier 1 hunt list
          </span>
        }
        actions={
          <span className="flex gap-2">
            <Button size="sm" variant="ghost" onClick={() => void download()} disabled={!hunt?.tier_1_total}>
              <span className="hidden sm:inline">Export for LinkedIn</span>
              <span className="sm:hidden">Export</span>
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setAdding((on) => !on)}>
              {adding ? "Cancel" : "Add"}
            </Button>
          </span>
        }
      />
      {hunt ? <p className="border-b border-line-subtle px-4 py-2 text-xs text-fg-muted">{hunt.tier_1_total} accounts, {hunt.approved} approved, {hunt.excluded} left out</p> : null}
      {adding ? (
        <form
          className="grid gap-3 border-b border-line-subtle px-4 py-3 md:grid-cols-[2fr_2fr_auto] md:items-end"
          onSubmit={(event) => {
            event.preventDefault();
            void add();
          }}
        >
          <Field label="Account">
            <AccountPicker value={picked} onChange={setPicked} />
          </Field>
          <Field label="Why Tier 1">
            <Input value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          <Button type="submit" disabled={!picked || !reason.trim() || setTier.isPending}>
            Add
          </Button>
        </form>
      ) : null}
      {query.isLoading ? (
        <Skeleton className="m-4 h-24" />
      ) : !hunt?.rows.length ? (
        <EmptyState title="No Tier 1 accounts yet" description="Add the accounts marketing and their owners should work until a meeting. Each one gets four setup tasks." />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {hunt.rows.map((row) => (
            <Row
              key={row.account_id}
              row={row}
              canApprove={canApprove}
              logOpen={open === row.account_id}
              onLog={() => setOpen(open === row.account_id ? null : row.account_id)}
              onApprove={() => approve.mutate({ accountId: row.account_id })}
              onExclude={(text) => exclude.mutate({ accountId: row.account_id, data: { reason: text } })}
              onRemove={(text) => setTier.mutate({ accountId: row.account_id, data: { tier: null, reason: text } })}
            />
          ))}
        </ul>
      )}
    </Card>
  );
}

function Row(props: { row: HuntRow; canApprove: boolean; logOpen: boolean; onLog: () => void; onApprove: () => void; onExclude: (reason: string | null) => void; onRemove: (reason: string) => void }) {
  const { row } = props;
  const askReason = (what: string) => window.prompt(what)?.trim() || null;
  return (
    <li className="px-4 py-3">
      <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 ${row.excluded ? "opacity-50" : ""}`}>
        <span className="min-w-0 font-medium">{row.name}</span>
        <span className="text-xs text-fg-muted">{row.domain}</span>
        {row.owner_name ? <span className="text-xs text-fg-muted">Owner {row.owner_name}</span> : null}
        {row.approved_at ? (
          <Tag color="green">Approved by {row.approved_by ?? "someone"}, {formatDay(row.approved_at)}</Tag>
        ) : (
          <Tag color="amber">Waiting approval</Tag>
        )}
        {row.excluded ? <Tag color="gray">Left out: {row.excluded_reasons.join(", ")}</Tag> : null}
      </div>
      {row.last_change ? <p className="mt-1 text-xs text-fg-muted">{row.last_change}</p> : null}
      <div className="mt-2 flex flex-wrap gap-2">
        {props.canApprove && !row.approved_at ? (
          <Button size="sm" variant="ghost" onClick={props.onApprove}>
            Approve
          </Button>
        ) : null}
        <Button size="sm" variant="ghost" onClick={() => (row.excluded ? props.onExclude(null) : props.onExclude(askReason("Why leave this account out?")))}>
          {row.excluded ? "Put back" : "Leave out"}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => { const text = askReason("Why take it off Tier 1?"); if (text) props.onRemove(text); }}>
          Remove
        </Button>
        <Button size="sm" variant="ghost" onClick={props.onLog}>
          Change log
        </Button>
      </div>
      {props.logOpen ? <AbmLog accountId={row.account_id} /> : null}
    </li>
  );
}
