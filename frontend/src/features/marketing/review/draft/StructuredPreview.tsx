import { Fragment } from "react";

import { type Obj, SOURCE_KEY, bareId, empty as bare, humanise, isObj, orderedKeys, plain, sourceWords, titleKey } from "./structured";

/** What each cited approved fact says, by fact id (the piece detail carries it): a Source cell shows these words, not the id. */
type Names = Record<string, string>;
/** True when a cell is nothing but source tags and ids, whatever its key is called. */
const sourceCell = (text: string): boolean => /\bS:[a-z_]+:[0-9a-f]{8}-/i.test(text) && text.replace(/\[?S:[a-z_]+:[0-9a-f-]{36}\]?/gi, "").replace(/[\s,;|]+/g, "") === "";

/** Nothing to show: no words, or only an id. */
const empty = (value: unknown): boolean => (Array.isArray(value) ? value.every(empty) : isObj(value) ? Object.values(value).every(empty) : bareId(value) || bare(value));

const PLACEHOLDER = /\[[^\]\n]*(?:confirm|tbc|tbd|placeholder|insert)[^\]\n]*\]/gi;
const escape = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** **bold** as bold text. Built as elements, never as HTML, so nothing in the words can run. */
function Bold({ text }: { text: string }) {
  return (
    <>
      {text.split(/\*\*([^*\n]+)\*\*/).map((part, index) => (index % 2 === 1 ? <strong key={index}>{part}</strong> : part))}
    </>
  );
}

/** Words with the [to confirm] placeholders and the quotes the Checker flagged marked, so a reader sees what is still open. */
function Rich({ text, highlights }: { text: string; highlights: string[] }) {
  const quotes = highlights.map((quote) => quote.trim()).filter((quote) => quote.length > 3 && text.includes(quote));
  const source = [PLACEHOLDER.source, ...quotes.map(escape)].join("|");
  return (
    <>
      {text.split(new RegExp(`(${source})`, "gi")).map((part, index) => {
        const marked = index % 2 === 1;
        return <Fragment key={index}>{marked ? <mark className="rounded bg-warning/20 px-0.5">{part}</mark> : <Bold text={part} />}</Fragment>;
      })}
    </>
  );
}

/** Any JSON value as something readable: words as paragraphs, lists as bullets, objects as a small table. Never raw JSON. */
function Value({ value, highlights, names, field = "" }: { value: unknown; highlights: string[]; names: Names; field?: string }) {
  const said = (text: string) => plain(SOURCE_KEY.test(field) || sourceCell(text) ? sourceWords(text, names) : text);
  if (typeof value === "string") {
    return (
      <p className="whitespace-pre-wrap text-sm">
        <Rich text={said(value)} highlights={highlights} />
      </p>
    );
  }
  if (typeof value === "number") return <p className="text-sm">{String(value)}</p>;
  if (typeof value === "boolean") return <p className="text-sm">{value ? "Yes" : "No"}</p>;
  if (Array.isArray(value)) {
    const items = value.filter((item) => !empty(item));
    if (items.every((item) => typeof item === "string" || typeof item === "number")) {
      return (
        <ul className="list-disc pl-5 text-sm">
          {items.map((item, index) => (
            <li key={index}>
              <Rich text={said(String(item))} highlights={highlights} />
            </li>
          ))}
        </ul>
      );
    }
    return (
      <div className="flex flex-col gap-2">
        {items.map((item, index) => (
          <div key={index} className="rounded-md border border-border-subtle p-2">
            <Value value={item} highlights={highlights} names={names} field={field} />
          </div>
        ))}
      </div>
    );
  }
  if (isObj(value)) {
    return (
      <dl className="grid grid-cols-[minmax(7rem,max-content)_1fr] gap-x-4 gap-y-1 text-sm">
        {Object.entries(value).filter(([, item]) => !empty(item)).map(([key, item]) => (
          <Fragment key={key}>
            <dt className="text-fg-muted">{humanise(key)}</dt>
            <dd>
              <Value value={item} highlights={highlights} names={names} field={key} />
            </dd>
          </Fragment>
        ))}
      </dl>
    );
  }
  return null;
}

/** Who a case study is about, in plain words: the label it was written under and whether the client may be named. */
function Client({ doc }: { doc: Obj }) {
  const label = typeof doc.client_label === "string" ? plain(doc.client_label).trim() : "";
  const named = typeof doc.named === "boolean" ? doc.named : null;
  if (!label && named === null) return null;
  return (
    <p className="rounded-md bg-surface-raised px-3 py-2 text-sm" aria-label="Who this is about">
      {label ? <>Client: {label}. </> : null}
      {named === null ? null : named ? "The client is named." : "The client is not named (anonymised)."}
    </p>
  );
}

/** A read-only view of a structured draft of any kind (a case study, a video script, a listing…): the headline as the title, then each part in its own titled block. */
export function StructuredPreview({ doc, highlights: raw = [], factNames: names = {} }: { doc: Obj; highlights?: string[]; factNames?: Names }) {
  const highlights = raw.map(plain);
  const head = titleKey(doc);
  const keys = orderedKeys(doc, [...(head ? [head] : []), "named", "client_label"]).filter((key) => !empty(doc[key]));
  return (
    <article aria-label="Draft preview" className="flex flex-col gap-4 rounded-md border border-border-subtle p-4">
      {head ? <h2 className="text-xl font-semibold">{plain(String(doc[head]))}</h2> : null}
      <Client doc={doc} />
      {keys.map((key) => (
        <section key={key} aria-label={humanise(key)}>
          <h3 className="mb-1 text-base font-medium">{humanise(key)}</h3>
          <Value value={doc[key]} highlights={highlights} names={names} field={key} />
        </section>
      ))}
    </article>
  );
}
