import { useState } from "react";

import { useChangeContentPieceToolDetails, useCreateContentPiece, useGetContentApprovalSettings } from "@/shared/api/generated/content/content";
import type { TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { KINDS } from "./pieces";

interface Props {
  team: TeamMember[] | undefined;
  onClose: () => void;
  onMade: (id: string) => void;
}

/** A manual draft: paste or write the text (or link to it), say who approves it. Nothing is posted from here. */
export function NewPieceDialog({ team, onClose, onMade }: Props) {
  const create = useCreateContentPiece();
  const saveDetails = useChangeContentPieceToolDetails();
  const standing = useGetContentApprovalSettings().data?.approvers;
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<string>("post");
  const [channel, setChannel] = useState("");
  const [approver, setApprover] = useState("");
  const [byline, setByline] = useState("");
  const [body, setBody] = useState("");
  const [link, setLink] = useState("");
  const [subject, setSubject] = useState("");
  const [tried, setTried] = useState(false);
  const problem = title.trim().length < 3 ? "Give the piece a title" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      const made = await create.mutateAsync({
        data: {
          title: title.trim(),
          kind: kind as (typeof KINDS)[number]["value"],
          body,
          ...(link.trim() ? { link: link.trim() } : {}),
          ...(channel.trim() ? { channel: channel.trim() } : {}),
          ...(approver ? { approver_id: approver } : {}),
          ...(kind === "founder_post" && byline ? { byline_id: byline } : {}),
        },
      });
      if (kind === "newsletter" && subject.trim()) {
        try {
          await saveDetails.mutateAsync({ pieceId: made.id, data: { details: { subject: subject.trim() } } }); // the subject line Brevo gets (the title is used when it is left empty)
        } catch {
          toast.error("The draft was started, but its subject wasn't saved. Set it on the piece.");
        }
      }
      toast.success("Draft started");
      onMade(made.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The draft wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="New piece"
      description="A draft for review. It is sent for review when you say so; once approved, a person makes it live."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={() => void save()}>
            Start draft
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <Field label="Title">
          <Input autoFocus value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Encore launch post" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Kind">
            <Select value={kind} onChange={(event) => setKind(event.target.value)}>
              {KINDS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Channel (optional)">
            <Input value={channel} onChange={(event) => setChannel(event.target.value)} placeholder="LinkedIn company page" />
          </Field>
        </div>
        <Field label="Approved by">
          <Select value={approver} onChange={(event) => setApprover(event.target.value)}>
            <option value="">{standing?.[kind] ? `${standing[kind].name} (standing approver)` : "Pick someone"}</option>
            {team?.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </Select>
        </Field>
        {kind === "founder_post" && (
          <Field label="Who is it for">
            <Select aria-label="Who the post is for" value={byline} onChange={(event) => setByline(event.target.value)}>
              <option value="">Pick the founder or leader</option>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {kind === "newsletter" && (
          <Field label="Subject line (optional)" hint="What the email's subject says. The title is used when this is empty.">
            <Input value={subject} onChange={(event) => setSubject(event.target.value)} placeholder="What changed in November" />
          </Field>
        )}
        <Field label="Draft">
          <Textarea rows={6} value={body} onChange={(event) => setBody(event.target.value)} placeholder="Paste or write the text" />
        </Field>
        <Field label="Link to the draft (optional)">
          <Input value={link} onChange={(event) => setLink(event.target.value)} placeholder="https://docs.google.com/..." />
        </Field>
      </form>
    </Dialog>
  );
}
