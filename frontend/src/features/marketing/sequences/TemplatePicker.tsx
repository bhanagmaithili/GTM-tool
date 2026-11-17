import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListContentSequencesQueryKey } from "@/shared/api/generated/content/content";
import { ApiError } from "@/shared/api/http";
import { Button, Dialog, EmptyState, Field, Input, Skeleton, toast } from "@/shared/ui";
import { rhythmText, stepLabel } from "./sequences";
import { useContentTemplates, useCreateFromTemplate } from "./templateApi";

const today = () => new Date().toISOString().slice(0, 10);

/** Start a sequence from a standard template for one content channel. It is made as a DRAFT with its channel set; nothing runs, no task is made, nothing is sent. */
export function TemplatePicker({ onClose, onMade }: { onClose: () => void; onMade: (id: string) => void }) {
  const templates = useContentTemplates();
  const create = useCreateFromTemplate();
  const client = useQueryClient();
  const [key, setKey] = useState<string | null>(null);
  const [program, setProgram] = useState("");
  const [start, setStart] = useState(today());
  const [planChannel, setPlanChannel] = useState("");
  const chosen = templates.data?.find((t) => t.key === key);
  const matches = chosen?.plan_channels ?? [];
  // The plan names its channels its own way ('Pillar pages (5)'): the draft is made for the plan channel, and a person picks when several match.
  const channel = chosen ? (matches.length > 1 ? planChannel : matches[0] ?? chosen.channel) : "";

  const make = async () => {
    if (!chosen) return;
    try {
      const made = await create.mutateAsync({ key: chosen.key, channel, program: program.trim() || null, start_date: start });
      // What came back must be this template's draft: never say 'made' (or open anything) for another sequence.
      if ((made.piece_kind && made.piece_kind !== chosen.piece_kind) || (made.channel && made.channel !== channel)) {
        toast.error(`The draft that came back is not the ${chosen.title} one. Close this and look in the list.`);
        await client.refetchQueries({ queryKey: getListContentSequencesQueryKey() });
        return;
      }
      toast.success("The draft is made. Send it for approval when the steps look right.");
      onMade(made.id);
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "The draft was not made. Try again.");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="New sequence from a template"
      description="A standard sequence for one content channel, made as a draft. Nothing runs and nothing is sent."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} disabled={!chosen || !channel} onClick={() => void make()}>
            Make the draft
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {templates.isLoading ? <Skeleton className="h-24 w-full" /> : null}
        {templates.data && templates.data.length === 0 ? <EmptyState title="No templates yet" /> : null}
        <ul className="flex max-h-72 flex-col gap-2 overflow-y-auto">
          {templates.data?.map((t) => (
            <li key={t.key}>
              <button type="button" aria-pressed={t.key === key} onClick={() => { setKey(t.key); setPlanChannel(""); }} className={`w-full rounded-lg border p-2 text-left text-sm ${t.key === key ? "border-accent bg-surface-muted" : "border-line"}`}>
                <span className="font-medium text-fg">{t.title}</span>
                <span className="block text-xs text-fg-muted">
                  {t.channel} · {rhythmText(t.rhythm, t.interval_days)} · {t.steps.map((s) => stepLabel(s.kind)).join(", ")}
                </span>
                {t.note ? <span className="block text-xs text-fg-muted">{t.note}</span> : null}
              </button>
            </li>
          ))}
        </ul>
        {chosen ? (
          <>
            <p className="text-sm text-fg-muted">
              The channel will be set to <strong>{matches.length > 1 ? "the plan channel you pick below" : channel}</strong>. {chosen.approver_ready ? "It goes to the head of marketing for approval." : "Nobody fills the head-of-marketing seat yet. An admin sets it by applying the Suggested chains in Review and send > Approval settings; until then pick an approver on the draft before sending it."}
            </p>
            {matches.length > 1 ? (
              <Field label="Plan channel">
                <select className="h-9 rounded-md border border-line bg-surface px-2 text-sm" value={planChannel} onChange={(event) => setPlanChannel(event.target.value)}>
                  <option value="">Pick one</option>
                  {matches.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </Field>
            ) : null}
            <Field label="Program (optional)">
              <Input value={program} onChange={(event) => setProgram(event.target.value)} placeholder="Leave empty if the channel isn't tied to one" />
            </Field>
            <Field label="First period starts">
              <Input type="date" value={start} onChange={(event) => setStart(event.target.value)} />
            </Field>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
