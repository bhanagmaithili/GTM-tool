import { useState } from "react";

import { createKnowledgeSource, getKnowledgeSource, uploadKnowledgePdf } from "@/shared/api/generated/knowledge/knowledge";
import type { KnowledgeSource, PicklistOption } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { fetchKnowledgeSource } from "@/shared/api/legacyIntegrations";
import { Button, Dialog, Field, Input, Segmented, Select, Textarea, toast } from "@/shared/ui";
import { AudiencePicker, ModePicker } from "./SourceFields";
import { isGoogleLink, toBase64, type Audience } from "./knowledge";

type Origin = "google" | "pdf" | "text";
const PDF_LIMIT = 15 * 1024 * 1024;

interface Props {
  kinds: PicklistOption[];
  onClose: () => void;
  onAdded: () => Promise<unknown>;
}

/** After a Google link is saved, fetch it straight away with the editor's connected account. */
async function fetchNow(source: KnowledgeSource): Promise<void> {
  const { status } = await fetchKnowledgeSource(source.id);
  if (status !== "error") {
    toast.success(`${source.title} is in`, { description: "Zippy can use it now." });
    return;
  }
  const latest = await getKnowledgeSource(source.id);
  toast.error("Saved, but the CRM couldn't read the file", { description: latest.error ?? undefined });
}

/** Add a document Zippy works from: a Google link, a PDF, or pasted text. */
export function AddSourceDialog({ kinds, onClose, onAdded }: Props) {
  const [origin, setOrigin] = useState<Origin>("google");
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState(kinds[0]?.value ?? "other");
  const [audience, setAudience] = useState<Audience[]>(["everyone"]);
  const [mode, setMode] = useState<"always" | "lookup">("lookup");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  const ready =
    title.trim() &&
    (origin === "google" ? isGoogleLink(url) : origin === "text" ? text.trim().length >= 20 : Boolean(file && file.size <= PDF_LIMIT));
  const common = { title: title.trim(), kind, audience, mode };

  const save = async () => {
    setBusy(true);
    try {
      if (origin === "text") {
        await createKnowledgeSource({ ...common, origin: "text", text });
        toast.success(`${common.title} is in`, { description: "Zippy can use it now." });
      } else if (origin === "google") {
        await fetchNow(await createKnowledgeSource({ ...common, origin: "google", url: url.trim() }));
      } else if (file) {
        await uploadKnowledgePdf({ ...common, file_name: file.name, data: await toBase64(file) });
        toast.success(`${common.title} is in`, { description: "Its text was read from the PDF." });
      }
      await onAdded();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That source wasn't added");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Add a source"
      description="A document the team works from. Zippy uses it to prep calls, debrief them and answer how Beacon sells."
      className="w-[min(36rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={busy} disabled={!ready} onClick={() => void save()}>
            Add source
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <Segmented
          label="Where it comes from"
          options={[
            { value: "google", label: "Google link" },
            { value: "pdf", label: "PDF" },
            { value: "text", label: "Paste text" },
          ]}
          value={origin}
          onChange={setOrigin}
        />
        {origin === "google" ? (
          <Field label="Google Docs, Sheets or Slides link" hint="Read with your connected Google account, and re-synced when the file changes." error={url && !isGoogleLink(url) ? "That isn't a Google Docs, Sheets, Slides or Drive link." : undefined}>
            <Input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://docs.google.com/document/d/…" />
          </Field>
        ) : origin === "pdf" ? (
          <Field label="PDF" hint="Its text is read once, when you add it. Up to 15 MB; a scanned PDF has no text to read." error={file && file.size > PDF_LIMIT ? "That PDF is over 15 MB." : undefined}>
            <Input
              type="file"
              accept="application/pdf"
              onChange={(event) => {
                const picked = event.target.files?.[0] ?? null;
                setFile(picked);
                if (picked && !title) setTitle(picked.name.replace(/\.pdf$/i, ""));
              }}
            />
          </Field>
        ) : (
          <Field label="Text" hint="Paste the document. Short ones (a few pages) Zippy keeps in mind as they are.">
            <Textarea value={text} onChange={(event) => setText(event.target.value)} rows={8} placeholder="Paste the document's text" />
          </Field>
        )}
        <Field label="Title">
          <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="BDR Training Manual" />
        </Field>
        <Field label="Kind">
          <Select value={kind} onChange={(event) => setKind(event.target.value)}>
            {kinds.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Field>
        <AudiencePicker value={audience} onChange={setAudience} />
        <ModePicker value={mode} onChange={setMode} />
      </div>
    </Dialog>
  );
}
