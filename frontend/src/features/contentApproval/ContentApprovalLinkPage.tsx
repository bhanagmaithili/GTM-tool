import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { Button, EmptyState, ErrorState, Field, Page, PageHeader, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { useApproveByApprovalLink, useSendBackByApprovalLink, useViewApprovalLink } from "./linkApi";

/**
 * An approval link (/content-approval?approve=TOKEN). Open to everyone signed in: an account owner is usually a Sales rep with no Marketing access, so this page shows the ONE piece the link was
 * made for, who asked, and two buttons. Nothing else of Marketing is reachable from here. The link works once, for the person it names.
 */
export default function ContentApprovalLinkPage() {
  const [params] = useSearchParams();
  const token = params.get("approve");
  const view = useViewApprovalLink(token);
  const approve = useApproveByApprovalLink();
  const sendBack = useSendBackByApprovalLink();
  const [note, setNote] = useState("");
  const [done, setDone] = useState<string | null>(null);

  const run = async (kind: "approve" | "back") => {
    if (!token) return;
    try {
      if (kind === "approve") await approve.mutateAsync({ token });
      else await sendBack.mutateAsync({ token, body: note.trim() });
      setDone(kind === "approve" ? "Approved. Thank you: it goes on to the next step." : "Sent back with your note.");
      toast.success(kind === "approve" ? "Approved" : "Sent back");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    }
  };

  return (
    <Page>
      <PageHeader title="Approve a piece" description="You were asked to check this one." />
      <div className="px-4 py-5 md:px-6">
        {!token ? (
          <EmptyState title="This link has no approval in it" description="Open the link from the message you were sent." />
        ) : done ? (
          <EmptyState icon={CheckCircle2} title={done} description="You can close this page." />
        ) : view.isLoading ? (
          <Skeleton className="h-64 w-full max-w-3xl" />
        ) : view.error || !view.data ? (
          <ErrorState title="This link can't be opened" description={view.error instanceof Error ? view.error.message : undefined} />
        ) : (
          <section className="flex max-w-3xl flex-col gap-4 rounded-lg border border-line bg-surface p-4">
            <header className="flex flex-col gap-1">
              <h2 className="text-base font-semibold break-words text-fg">{view.data.title}</h2>
              <p className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
                <Tag>{view.data.kind.replace(/_/g, " ")}</Tag>
                {view.data.requested_by ? <span>Asked by {view.data.requested_by.name}</span> : null}
                {view.data.step ? <span>{view.data.step}</span> : null}
              </p>
            </header>
            <p className="max-h-[50vh] overflow-auto text-sm break-words whitespace-pre-wrap text-fg">{view.data.body}</p>
            <Field label="If it needs changes, say what">
              <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" loading={approve.isPending} disabled={sendBack.isPending} onClick={() => void run("approve")}>
                Approve
              </Button>
              <Button loading={sendBack.isPending} disabled={approve.isPending || note.trim() === ""} onClick={() => void run("back")}>
                Send back
              </Button>
            </div>
          </section>
        )}
      </div>
    </Page>
  );
}
