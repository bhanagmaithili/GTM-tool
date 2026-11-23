import { Editor, type Extensions } from "@tiptap/react";
import { Image } from "@tiptap/extension-image";
import { Markdown } from "@tiptap/markdown";
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import StarterKit from "@tiptap/starter-kit";

import { imageWithResolver, type ResolveImage } from "./crmImage";
import { cleanMarkdown } from "./markdownClean";

/** The schema is the spike's (StarterKit, table, image), so a body written with code, a rule or an image already in it comes back whole. The TOOLBAR is what is limited to what Framer's reader (page_html.py) renders: headings 2 and 3, bold, italic, link, bullets, numbered, quote, table, rule. */
export const richExtensions = (resolveImage?: ResolveImage): Extensions => [
  StarterKit.configure({ link: { openOnClick: false } }),
  Table,
  TableRow,
  TableHeader,
  TableCell,
  resolveImage ? imageWithResolver(resolveImage) : Image,
  Markdown,
];

/** The editor's Markdown, cleaned for Framer. */
export const readMarkdown = (editor: Editor) => cleanMarkdown(editor.getMarkdown());

/** Markdown in, editor, Markdown out (headless; used by the tests and nothing else). */
export function roundTrip(md: string): string {
  const editor = new Editor({ element: document.createElement("div"), extensions: richExtensions(), content: md, contentType: "markdown" });
  const out = readMarkdown(editor);
  editor.destroy();
  return out;
}
