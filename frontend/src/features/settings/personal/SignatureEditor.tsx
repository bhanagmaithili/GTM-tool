import { Send } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { isApiError } from "@/shared/api/http";
import { Button, MessageEditor, toast } from "@/shared/ui";

interface Props {
  label: string;
  value: string | null | undefined;
  canEdit: boolean;
  onSave: (signature: string) => Promise<unknown>;
  /** Left out where only its owner could send one. */
  onTest?: () => Promise<{ to: string; sent_from: string }>;
  /** Why a test can't go from here right now. */
  testBlocked?: string | null;
  children?: ReactNode;
}

/** What goes under everything sent from an address, in the same editor as the email itself, and a test only its owner gets. */
export function SignatureEditor({ label, value, canEdit, onSave, onTest, testBlocked, children }: Props) {
  const [words, setWords] = useState(value ?? "");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  useEffect(() => setWords(value ?? ""), [value]);
  const changed = words.trim() !== (value ?? "").trim();
  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const save = () =>
    act(async () => {
      await onSave(words);
      toast.success("Signature saved");
    });
  const test = () =>
    act(async () => {
      // A test shows what's kept, so it keeps what's on the screen first.
      if (changed) await onSave(words);
      const went = await onTest?.();
      if (!went) return;
      const at = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
      setSent(`Test sent to ${went.to} from ${went.sent_from} at ${at}. It's marked as a test and counts toward nothing.`);
      toast.success("Test mail sent", { description: `Check ${went.to}.` });
    });
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <MessageEditor aria-label={label} minRows={3} value={words} readOnly={!canEdit} onChange={setWords} />
      {canEdit ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <Button size="sm" variant="primary" disabled={busy || !changed} onClick={() => void save()}>
            Save
          </Button>
          {onTest ? (
            <Button size="sm" disabled={busy || Boolean(testBlocked)} title={testBlocked ?? undefined} onClick={() => void test()}>
              <Send aria-hidden className="size-3.5" /> Send test mail
            </Button>
          ) : null}
          {children}
        </div>
      ) : null}
      {testBlocked && canEdit && onTest ? <p className="text-xs break-words text-fg-muted">{testBlocked}</p> : null}
      {sent ? (
        <p role="status" className="text-xs break-words text-success">
          {sent}
        </p>
      ) : null}
    </div>
  );
}
