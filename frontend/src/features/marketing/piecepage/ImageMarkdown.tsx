import { Fragment } from "react";

import { Markdown } from "@/features/zippy/Markdown";
import { CrmImage } from "./CrmImages";

const IMAGE = /!\[([^\]]*)\]\(([^)\s]+)\)/g;

/** Markdown for reading, with its images drawn (the shared Markdown renderer has none): each ![alt](address) becomes the picture or a plain "Image not found" box; the words around it render as before. */
export function ImageMarkdown({ text }: { text: string }) {
  if (!text.includes("![")) return <Markdown text={text} />;
  const parts: { text?: string; src?: string; alt?: string }[] = [];
  let last = 0;
  for (const m of text.matchAll(IMAGE)) { parts.push({ text: text.slice(last, m.index) }, { src: m[2], alt: m[1] }); last = m.index! + m[0].length; }
  parts.push({ text: text.slice(last) });
  return <div className="flex flex-col gap-2">{parts.map((p, i) => (p.src ? <div key={i}><CrmImage src={p.src} alt={p.alt ?? ""} /></div> : p.text?.trim() ? <Fragment key={i}><Markdown text={p.text} /></Fragment> : null))}</div>;
}
