import { useQueryClient } from "@tanstack/react-query";
import { BadgeCheck } from "lucide-react";
import { useState } from "react";
import { Navigate } from "react-router-dom";

import { commentFromTheApprovalsPage, decideFromTheApprovalsPage, getListAllEventApprovalsQueryKey, sendApprovalEmailTest, useListAllEventApprovals } from "@/shared/api/generated/events/events";
import type { FinanceApproval } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useAuth } from "@/shared/session/auth";
import { useMe } from "@/shared/session/me";
import { APPROVALS_CAPABILITIES, isFinanceRole } from "@/shared/session/roles";
import { meCan } from "@/shared/session/can";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton, toast } from "@/shared/ui";
import { ApprovalRequestCard } from "./ApprovalRequestCard";

type Show = "waiting" | "all";

/**
 * Every event's approval requests in one place, newest first: what it is for, the amount, who asked and answered, who is still needed
 * and the event's files. For Finance and for the people who run events; the server decides who may answer (the approval order names them).
 * Nothing here sends anything.
 */
export default function ApprovalsPage() {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const { data: me } = useMe();
  const [show, setShow] = useState<Show>("waiting");
  const params = { show };
  const query = useListAllEventApprovals(params);
  if (me && !APPROVALS_CAPABILITIES.some((capability) => meCan(me, capability))) return <Navigate to="/" replace />;
  const refresh = () => queryClient.invalidateQueries({ queryKey: [getListAllEventApprovalsQueryKey()[0]] });
  const fail = (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't save.");
  const decide = async (approval: FinanceApproval, decision: string, reason: string | null) => {
    try {
      await decideFromTheApprovalsPage(approval.id, { decision: decision as "approve", reason });
      await refresh();
    } catch (error) {
      fail(error);
    }
  };
  const comment = async (approval: FinanceApproval, text: string) => {
    try {
      await commentFromTheApprovalsPage(approval.id, { text });
      await refresh();
    } catch (error) {
      fail(error);
    }
  };
  const sendTest = async () => {
    try {
      const result = await sendApprovalEmailTest();
      toast.success(result.detail);
    } catch (error) {
      fail(error);
    }
  };
  const body = (() => {
    if (query.isLoading) return <Skeleton className="h-64" />;
    if (query.error || !query.data) return <ErrorState title="Approvals didn't load" />;
    if (query.data.items.length === 0) return <EmptyState title={show === "waiting" ? "Nothing is waiting" : "No approval requests yet"} description="Requests appear here when someone asks for an approval on an event." />;
    return (
      <div className="space-y-3" data-tour="approvals-list">
        {query.data.items.map((approval) => (
          <ApprovalRequestCard key={approval.id} approval={approval} linkEvent={!isFinanceRole(user?.role)} onDecide={decide} onComment={comment} />
        ))}
      </div>
    );
  })();
  return (
    <Page>
      <PageHeader
        icon={<IconMark><BadgeCheck /></IconMark>}
        title="Approvals"
        description="Event approval requests in one place: what each is for, the amount, who has answered and who is still needed. Nothing here sends anything."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {meCan(me, "manage_sourcing") ? <Button size="sm" variant="ghost" onClick={sendTest}>Send a test email to me</Button> : null}
            <Segmented<Show> label="Show" value={show} onChange={setShow} options={[{ value: "waiting", label: query.data && show === "waiting" ? `Waiting (${query.data.waiting})` : "Waiting" }, { value: "all", label: "All" }]} />
          </div>
        }
      />
      {body}
    </Page>
  );
}
