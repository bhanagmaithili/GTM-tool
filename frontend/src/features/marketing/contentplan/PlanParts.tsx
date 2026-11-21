import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { useAddSlot } from "./planApi";

export function AddPieceDialog({ channels, defaultChannel, onClose }: { channels: string[]; defaultChannel: string; onClose: () => void }) {
  const add = useAddSlot();
  const [channel, setChannel] = useState(defaultChannel || channels[0] || "");
  const [date, setDate] = useState("");
  const [topic, setTopic] = useState("");
  const save = async () => {
    try {
      await add.mutateAsync({ channel, publish_on: date, ...(topic.trim() ? { topic: topic.trim() } : {}) });
      toast.success("Added to To plan.");
      onClose();
    } catch (error) {
      toast.error(error instanceof ApiError && error.status === 404 ? "Adding a piece by hand isn't available yet." : error instanceof Error ? error.message : "That didn't work");
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side="right" title="Add an unplanned piece">
      <div className="flex flex-col gap-4">
        <p className="text-sm text-fg-muted">A piece you add by hand lands in To plan. Pick a working day; write its brief there. Nothing starts until its day.</p>
        <Field label="Channel">
          <Select value={channel} onChange={(e) => setChannel(e.target.value)}>
            {channels.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Publish date">
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label="Topic (optional)">
          <Input value={topic} onChange={(e) => setTopic(e.target.value)} />
        </Field>
        <div className="flex gap-2">
          <Button disabled={add.isPending || !channel || !date} onClick={save}>
            Add to To plan
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
