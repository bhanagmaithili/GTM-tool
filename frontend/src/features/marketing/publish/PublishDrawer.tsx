import { useState } from "react";
import { Link } from "react-router-dom";

import { useListPieceFiles } from "@/shared/api/generated/content/content";

import { whenText } from "./whenText";
import { Button, Field, Input, Select, Tag, toast } from "@/shared/ui";
import { copyText, plainText } from "../toolpublish/copyText";
import { BrevoDraftBlock } from "./BrevoDraftBlock";
import { FramerDraft } from "./FramerDraft";
import { PackageBlock } from "./PackageBlock";
import { type PublishRow, useChooseProfile, useMarkPosted } from "./publishApi";

const LINKEDIN = "https://www.linkedin.com/";
const DESTINATION = { framer: "Framer", linkedin: "LinkedIn", brevo: "Brevo", youtube: "YouTube", chat: "Internal chat space", other: "Other (manual)" } as const;
const say = (error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't go through. Nothing was posted.");

/** One piece on its way out, in a right-hand drawer. Framer and Brevo are only shown (a person publishes or sends there). LinkedIn is by hand: copy, open, post, then say where. The CRM posts, sends and schedules nothing. */
export function PublishDrawer({ row, onClose }: { row: PublishRow; onClose: () => void }) {
  const choose = useChooseProfile();
  const files = useListPieceFiles(row.piece_id, { query: { staleTime: 10_000 } }).data?.files ?? [];
  const mark = useMarkPosted();
  const [address, setAddress] = useState("");
  const [refusal, setRefusal] = useState<string | null>(null); // the server's own words stay on the drawer (a toast alone is easy to miss)
  const linkedin = row.destination === "linkedin";
  const chosen = row.profiles.find((p) => p.key === row.profile) ?? null;
  const opens = chosen?.url ?? row.profiles.find((p) => p.key === "company")?.url ?? LINKEDIN;
  const copy = async () => (await copyText(plainText(row.text))) ? toast.success("Text copied") : toast.error("Couldn't copy. Select the text and copy it by hand.");
  const open = () => window.open(opens, "_blank", "noopener,noreferrer");
  const pick = async (profile: string) => {
    try {
      await choose.mutateAsync({ pieceId: row.piece_id, profile });
    } catch (error) {
      say(error);
    }
  };
  const posted = async () => {
    setRefusal(null);
    try {
      await mark.mutateAsync({ pieceId: row.piece_id, url: address.trim() });
      toast.success("Marked as posted");
      onClose();
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : "That didn't go through. Nothing was posted.");
      say(error);
    }
  };
  return (
    <aside aria-label={`Publish: ${row.title}`} className="fixed inset-y-0 right-0 z-30 flex w-[min(100vw,max(45rem,70vw))] flex-col gap-3 overflow-y-auto border-l border-line bg-surface p-4 shadow-lg">
      <div className="flex items-start justify-between gap-2">
        <h2 className="text-base font-semibold">{row.title}{row.is_test ? <Tag color="gray" className="ml-2">Test</Tag> : null}</h2>
        <Button variant="ghost" onClick={onClose}>Close</Button>
      </div>
      <dl className="grid grid-cols-[8rem_1fr] gap-y-1 text-sm">
        <dt className="text-fg-muted">Destination</dt>
        <dd>{DESTINATION[row.destination]}</dd>
        <dt className="text-fg-muted">Publish date</dt>
        <dd>{row.publish_date ? whenText(row.publish_date) : "Not set"}</dd>
        {row.state === "posted" ? (
          <>
            <dt className="text-fg-muted">Posted</dt>
            <dd>{[row.posted_at ? whenText(row.posted_at) : null, row.posted_by ? `by ${row.posted_by}` : null].filter(Boolean).join(" ") || "Yes"}</dd>
            <dt className="text-fg-muted">Post address</dt>
            <dd className="break-all">{row.post_address ? <a className="text-brand underline" href={row.post_address} target="_blank" rel="noreferrer">{row.post_address}</a> : "No address"}</dd>
          </>
        ) : null}
      </dl>
      <p className="text-sm text-fg-muted">{row.note}</p>
      <Link className="text-sm text-brand underline" to={`/marketing/pieces/${row.piece_id}`}>Open piece</Link>
      {files.length > 0 ? <section aria-label="Files"><h3 className="text-xs font-medium text-fg-muted">Files ({files.length})</h3><ul className="list-disc pl-5 text-sm">{files.map((f) => <li key={f.id} className="break-all">{f.name}{f.is_cover ? " (cover)" : ""}</li>)}</ul></section> : null}
      {linkedin && row.state !== "posted" ? (
        <Field label="Profile" hint="Chosen by the author. LinkedIn only.">
          <Select value={row.profile ?? ""} disabled={choose.isPending} onChange={(event) => void pick(event.target.value)}>
            <option value="" disabled>Choose a profile</option>
            {row.profiles.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </Select>
        </Field>
      ) : null}
      {row.brevo ? <BrevoDraftBlock pieceId={row.piece_id} brevo={row.brevo} /> : null}
      {row.package ? <PackageBlock pack={row.package} /> : null}
      {row.framer ? <FramerDraft pieceId={row.piece_id} framer={row.framer} /> : null}
      <Field label="Text">
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-md border border-line p-2 text-sm">{row.text}</pre>
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => void copy()}>Copy text</Button>
        {linkedin && row.state !== "posted" ? <Button onClick={open}>Open LinkedIn</Button> : null}
      </div>
      {row.can_mark_posted ? (
        <div className="flex flex-col gap-2">
          <Field label="Post address" hint={linkedin ? "Required. The address of the post on LinkedIn." : "Required. Where you posted it. A test address is fine."}>
            <Input value={address} onChange={(event) => setAddress(event.target.value)} placeholder={linkedin ? "https://www.linkedin.com/posts/..." : "https://… (a test address is fine)"} />
          </Field>
          {refusal ? <p role="alert" className="text-sm text-danger">{refusal}</p> : null}
          <div>
            <Button variant="primary" disabled={!address.trim() || mark.isPending} onClick={() => void posted()}>Mark as posted</Button>
          </div>
        </div>
      ) : null}
      {row.state === "posted" ? <Tag color="green">Posted</Tag> : null}
    </aside>
  );
}
