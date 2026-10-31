import { useEffect, useState } from "react";

import { commentOnSourcedAccounts, ignoreSourcedAccounts } from "@/shared/api/generated/sourcing/sourcing";
import type { IgnoreAccountsReason } from "@/shared/api/generated/model";
import { uploadVoiceComment } from "@/shared/api/legacySourcing";
import { formatDay } from "@/shared/lib/format";
import { Button, Dialog, Field, Input, Select, Textarea } from "@/shared/ui";
import { reportError, reportResult, useRefreshSourcing } from "./useRefreshSourcing";
import { useVoiceNote } from "./useVoiceNote";
import { VoiceCapture } from "./VoiceCapture";

const REASONS: { value: IgnoreAccountsReason; label: string; hint: string }[] = [
  { value: "not_a_fit", label: "Not a fit", hint: "Stays out of research until the date below." },
  { value: "review_later", label: "Review later", hint: "Comes back on the date you choose." },
  { value: "duplicate", label: "Duplicate", hint: "Stays out of research." },
  { value: "other", label: "Other", hint: "Stays out of research." },
];

function plural(count: number): string {
  return count === 1 ? "this account" : `these ${count} accounts`;
}

interface Target {
  ids: string[];
  onClose: () => void;
  onDone?: () => void;
}

/** Ignore with a reason and when it comes back, and optionally say why, typed or spoken. */
export function IgnoreDialog({ ids, onClose, onDone, defaults, initialReason }: Target & { defaults: Record<string, string>; initialReason?: IgnoreAccountsReason }) {
  const refresh = useRefreshSourcing();
  const voice = useVoiceNote();
  const [reason, setReason] = useState<IgnoreAccountsReason>(initialReason ?? "not_a_fit");
  const [date, setDate] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const open = ids.length > 0;
  useEffect(() => {
    if (open) {
      setReason(initialReason ?? "not_a_fit");
      setNote("");
      voice.clear();
    }
    // Only when the dialog opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  useEffect(() => setDate(defaults[reason] ?? ""), [reason, defaults]);
  const save = async () => {
    setSaving(true);
    try {
      const result = await ignoreSourcedAccounts({ ids, reason, review_after: reason === "review_later" && date ? date : undefined, comment: note.trim() || undefined });
      if (voice.note && result.changed) await uploadVoiceComment(voice.note, ids, "note");
      reportResult(result, (count) => `Ignored ${count === 1 ? "the account" : `${count} accounts`}`);
      refresh();
      onDone?.();
      onClose();
    } catch (error) {
      reportError(error, "Couldn't ignore that");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={`Ignore ${plural(ids.length)}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" onClick={save} disabled={saving || voice.recording || (reason === "review_later" && !date)}>
            {saving ? "Saving…" : "Ignore"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Reason" hint={REASONS.find((option) => option.value === reason)?.hint}>
          <Select value={reason} onChange={(event) => setReason(event.target.value as IgnoreAccountsReason)}>
            {REASONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Field>
        {reason === "review_later" ? (
          <Field label="Review on">
            <Input type="date" value={date} onChange={(event) => setDate(event.target.value)} />
          </Field>
        ) : reason === "not_a_fit" && defaults.not_a_fit ? (
          <p className="text-xs text-fg-muted">Can be researched again from {formatDay(defaults.not_a_fit)}.</p>
        ) : null}
        <Field label="Comment (optional)">
          <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
        </Field>
        <VoiceCapture voice={voice} />
      </div>
    </Dialog>
  );
}

/** Ask Studio to look again, typed or spoken. A spoken comment reaches Studio once it's written out. */
export function CommentDialog({ ids, onClose, onDone }: Target) {
  const refresh = useRefreshSourcing();
  const voice = useVoiceNote();
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const open = ids.length > 0;
  useEffect(() => {
    if (open) {
      setText("");
      voice.clear();
    }
    // Only when the dialog opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const save = async () => {
    setSaving(true);
    try {
      const result = voice.note ? await uploadVoiceComment(voice.note, ids, "comment") : await commentOnSourcedAccounts({ ids, text: text.trim() });
      reportResult(result, (count) => (voice.note ? "Recording saved. It goes to Studio once it's written out." : `Sent back for rework: ${count === 1 ? "1 account" : `${count} accounts`}`));
      refresh();
      onDone?.();
      onClose();
    } catch (error) {
      reportError(error, "Couldn't save that comment");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={`Comment on ${plural(ids.length)}`}
      description="Studio researches it again with what you say, and it comes back here with what changed."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" onClick={save} disabled={saving || voice.recording || !(voice.note || text.trim())}>
            {saving ? "Sending…" : "Send for rework"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="What should change?">
          <Textarea rows={4} value={text} disabled={Boolean(voice.note) || voice.recording} onChange={(event) => setText(event.target.value)} />
        </Field>
        <VoiceCapture voice={voice} />
      </div>
    </Dialog>
  );
}
