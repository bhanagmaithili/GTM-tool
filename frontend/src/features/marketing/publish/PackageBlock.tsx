import { Button, toast } from "@/shared/ui";
import { copyText, plainText } from "../toolpublish/copyText";
import type { PackageView } from "./publishApi";

const copy = async (text: string) => ((await copyText(plainText(text))) ? toast.success("Copied") : toast.error("Couldn't copy. Select the text and copy it by hand."));

function Part({ label, text }: { label: string; text: string }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-fg-muted">{label}</span>
        <Button variant="ghost" onClick={() => void copy(text)} aria-label={`Copy ${label}`}>Copy</Button>
      </div>
      <p className="whitespace-pre-wrap break-words rounded-md border border-line bg-surface-muted p-2 text-sm">{text}</p>
    </div>
  );
}

/** What the packager made for this piece: the message, its captions, the tracked link and how to share it. Shown, never sent: a person copies and shares it. */
export function PackageBlock({ pack }: { pack: PackageView }) {
  return (
    <section aria-label="Package" className="flex flex-col gap-3 rounded-md border border-line p-3">
      <h3 className="text-sm font-semibold">Package from the agent</h3>
      {pack.message_text ? <Part label="Message" text={pack.message_text} /> : null}
      {pack.captions.map((c, i) => <Part key={`${c.label}-${i}`} label={c.label ? `Caption: ${c.label}` : "Caption"} text={c.text} />)}
      {pack.rows?.length ? (
        <dl className="grid grid-cols-[8rem_1fr] gap-y-1 text-sm">
          {pack.rows.map((r) => (
            <div key={r.label} className="contents">
              <dt className="text-fg-muted">{r.label}</dt>
              <dd className="break-words">{r.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {pack.link ? <Part label="Link" text={pack.link} /> : null}
      {pack.how_to_share.length ? (
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium text-fg-muted">How to share</span>
          <ol className="list-decimal pl-5 text-sm">{pack.how_to_share.map((step, i) => <li key={i} className="break-words">{step}</li>)}</ol>
        </div>
      ) : null}
    </section>
  );
}
