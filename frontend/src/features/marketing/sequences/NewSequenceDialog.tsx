import { useState } from "react";

import { useCreateContentSequence } from "@/shared/api/generated/content/content";
import type { ContentSequenceCreateRhythm, TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { KINDS } from "../review/pieces";
import { ProgramChannel } from "./ProgramChannel";
import { ApproverSelect } from "./ApproverSelect";
import { approverPart, RHYTHMS } from "./sequences";

interface Props {
  team: TeamMember[] | undefined;
  onClose: () => void;
  onMade: (id: string) => void;
}

const today = () => new Date().toISOString().slice(0, 10);

/** A repeating content job: what it makes, how often, and who approves it. Steps are added next. Nothing runs until it is approved. */
export function NewSequenceDialog({ team, onClose, onMade }: Props) {
  const create = useCreateContentSequence();
  const [name, setName] = useState("");
  const [channel, setChannel] = useState("");
  const [program, setProgram] = useState("");
  const [kind, setKind] = useState("post");
  const [rhythm, setRhythm] = useState<ContentSequenceCreateRhythm>("weekly");
  const [days, setDays] = useState("7");
  const [start, setStart] = useState(today());
  const [approver, setApprover] = useState("");
  const [second, setSecond] = useState("");
  const [themeRequest, setThemeRequest] = useState("");
  const [persona, setPersona] = useState("");
  const [motion, setMotion] = useState("");
  const [tried, setTried] = useState(false);
  const problem = name.trim().length < 3 ? "Give the sequence a name" : rhythm === "custom" && !(Number(days) >= 1) ? "Say how many days between periods" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      const made = await create.mutateAsync({
        data: {
          name: name.trim(),
          piece_kind: kind as (typeof KINDS)[number]["value"],
          rhythm,
          start_date: start,
          ...(rhythm === "custom" ? { interval_days: Number(days) } : {}),
          ...(channel.trim() ? { channel: channel.trim() } : {}),
          ...(program ? { program } : {}),
          ...(approver ? (({ id, role }) => (id ? { approver_id: id } : { approver_role: role! }))(approverPart(approver)) : {}),
          ...(second ? (({ id, role }) => (id ? { second_approver_id: id } : { second_approver_role: role! }))(approverPart(second)) : {}),
          ...(themeRequest.trim() ? { theme_request: themeRequest.trim() } : {}),
          ...(persona.trim() ? { persona: persona.trim() } : {}),
          ...(motion.trim() ? { motion: motion.trim() } : {}),
        },
      });
      toast.success("Sequence started");
      onMade(made.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The sequence wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="New sequence"
      description="A repeating content job, like a weekly post. Add its steps next, then send it for approval."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={() => void save()}>
            Start sequence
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
        <Field label="Name">
          <Input autoFocus value={name} onChange={(event) => setName(event.target.value)} placeholder="Weekly LinkedIn post" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Makes">
            <Select value={kind} onChange={(event) => setKind(event.target.value)}>
              {KINDS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <ProgramChannel
            program={program}
            channel={channel}
            onChange={(next) => {
              setProgram(next.program);
              setChannel(next.channel);
            }}
          />
          <Field label="Repeats">
            <Select value={rhythm} onChange={(event) => setRhythm(event.target.value as ContentSequenceCreateRhythm)}>
              {RHYTHMS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          {rhythm === "custom" ? (
            <Field label="Days between periods">
              <Input type="number" min={1} value={days} onChange={(event) => setDays(event.target.value)} />
            </Field>
          ) : null}
          <Field label="First period starts">
            <Input type="date" value={start} onChange={(event) => setStart(event.target.value)} />
          </Field>
          <Field label="Approved by">
            <ApproverSelect value={approver} onChange={setApprover} team={team} empty="Pick someone" />
          </Field>
          <Field label="Then approved by (optional)">
            <ApproverSelect value={second} onChange={setSecond} team={team} empty="No second approver" />
          </Field>
        </div>
        <Field label="Theme request" hint="What the first task asks for. Leave it empty for the usual wording.">
          <Textarea rows={3} maxLength={2000} value={themeRequest} onChange={(event) => setThemeRequest(event.target.value)} placeholder="Pick this week's customer story and the angle" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Audience (optional)" hint="Who the content is for.">
            <Input maxLength={300} value={persona} onChange={(event) => setPersona(event.target.value)} placeholder="Head of Implementation" />
          </Field>
          <Field label="Motion (optional)" hint="Letter A to E and who it is for.">
            <Input maxLength={120} value={motion} onChange={(event) => setMotion(event.target.value)} placeholder="B - SI partner leads" />
          </Field>
        </div>
      </form>
    </Dialog>
  );
}
