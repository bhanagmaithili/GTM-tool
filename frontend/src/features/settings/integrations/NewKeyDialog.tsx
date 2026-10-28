import { Copy } from "lucide-react";
import { useState } from "react";

import { createIntegrationKey, useGetLeadSources } from "@/shared/api/generated/intake/intake";
import type { KeyCreated } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { secondChoices, secondKind } from "@/shared/lib/channels";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";

/** A key for one sender, filed under a marketing source. The key is shown once, here. */
export function NewKeyDialog({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const sources = useGetLeadSources({ query: { staleTime: 5 * 60_000 } });
  const [name, setName] = useState("");
  const [source, setSource] = useState("other");
  const [detail, setDetail] = useState("Website");
  const [item, setItem] = useState("");
  const [made, setMade] = useState<KeyCreated | null>(null);
  const [error, setError] = useState<string | null>(null);
  const options = sources.data ?? [];
  const picked = options.find((option) => option.value === source);
  const needsDetail = Boolean(picked?.flags?.needs_detail || picked?.flags?.needs_event);
  // A channel with options files its leads under one of them, as marketing leads need.
  const pickOption = secondKind(picked) === "option";
  const channel = needsDetail ? `${source}:${detail.trim()}` : pickOption ? `${source}:${item}` : source;

  const create = async () => {
    setError(null);
    try {
      setMade(await createIntegrationKey({ name: name.trim(), channel }));
      onCreated();
    } catch (problem) {
      setError(isApiError(problem) ? problem.message : "The key wasn't created. Try again.");
    }
  };
  const copy = async (text: string) => {
    await navigator.clipboard.writeText(text).catch(() => undefined);
    toast.success("Key copied");
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={made ? "Copy the key now" : "New sender key"}
      description={
        made ? "It isn't shown again. Paste it into the sender's settings; if it's lost, revoke it and make a new one." : "One key per sender, so each can be revoked on its own."
      }
      footer={
        made ? (
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        ) : (
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="primary" disabled={!name.trim() || (needsDetail && !detail.trim()) || (pickOption && !item)} onClick={() => void create()}>
              Create the key
            </Button>
          </>
        )
      }
    >
      {made ? (
        <div className="flex items-center gap-2 rounded-md border border-line bg-surface-raised p-2">
          <code className="min-w-0 flex-1 truncate font-mono text-xs text-fg">{made.key}</code>
          <Button size="sm" onClick={() => void copy(made.key)}>
            <Copy /> Copy
          </Button>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {error ? <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p> : null}
          <Field label="Who sends with it">
            <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Website forms" autoFocus />
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Its leads are filed under">
              <Select value={source} onChange={(event) => (setSource(event.target.value), setItem(""))}>
                {options.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            {needsDetail ? (
              <Field label={picked?.flags?.needs_event ? "Event" : "Which"}>
                <Input value={detail} onChange={(event) => setDetail(event.target.value)} />
              </Field>
            ) : pickOption ? (
              <Field label="Option">
                <Select value={item} onChange={(event) => setItem(event.target.value)}>
                  <option value="">Pick the option</option>
                  {secondChoices(picked, [], "").map((choice) => (
                    <option key={choice} value={choice}>
                      {choice}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
          </div>
        </div>
      )}
    </Dialog>
  );
}
