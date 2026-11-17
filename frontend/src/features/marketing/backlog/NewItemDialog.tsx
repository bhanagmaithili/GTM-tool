import { useState } from "react";

import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";
import { useAddBacklogItem } from "./backlogApi";

/** Add an idea to a channel's backlog. It starts Accepted: it is the owner's own decision. An idea that is already in the backlog, was rejected or is already posted is refused. */
export function NewItemDialog({ channelId, channelName, onClose, onMade }: { channelId: string; channelName: string; onClose: () => void; onMade: (id: string) => void }) {
  const add = useAddBacklogItem();
  const [title, setTitle] = useState("");
  const [why, setWhy] = useState("");
  const [phrase, setPhrase] = useState("");
  const [audience, setAudience] = useState("");
  const [angle, setAngle] = useState("");
  const [tried, setTried] = useState(false);
  const problem = title.trim().length < 3 ? "Give the idea a title" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    try {
      const made = await add.mutateAsync({
        channel_id: channelId,
        title: title.trim(),
        ...(why.trim() ? { why_now: why.trim() } : {}),
        ...(phrase.trim() ? { target_phrase: phrase.trim() } : {}),
        ...(audience.trim() ? { audience: audience.trim() } : {}),
        ...(angle.trim() ? { angle: angle.trim() } : {}),
      });
      toast.success("Idea added");
      onMade(made.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The idea wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !add.isPending && onClose()}
      title="Add an idea"
      description={`For ${channelName}. It starts Accepted: the next accepted idea is the theme of the next run.`}
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={add.isPending} onClick={() => void save()}>
            Save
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
          <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Pillar page: What is implementation automation?" />
        </Field>
        <Field label="Why now">
          <Textarea value={why} onChange={(event) => setWhy(event.target.value)} rows={2} placeholder="What changed, or what we saw" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Target phrase">
            <Input value={phrase} onChange={(event) => setPhrase(event.target.value)} />
          </Field>
          <Field label="Audience">
            <Input value={audience} onChange={(event) => setAudience(event.target.value)} />
          </Field>
        </div>
        <Field label="Angle">
          <Input value={angle} onChange={(event) => setAngle(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
