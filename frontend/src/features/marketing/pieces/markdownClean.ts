/** What the editor writes is cleaned on every save so the Framer reader (page_html.py: no backslash escapes, no entities) sees the words as typed. Same seven lines the spike proved on 34 real-shaped bodies:
 *  &amp; &lt; &gt; back to characters; \[S:fact:id\] source markers un-escaped; intra-word \_ and spaced \* un-escaped; \[plain brackets\] un-escaped; an auto-linked bare address turned back into the bare address (otherwise Framer nests two links). */
export const cleanMarkdown = (md: string) =>
  md
    .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/\\\[(S:[^\]\\]*)\\\]/g, "[$1]")
    .replace(/(?<=\w)\\_(?=\w)/g, "_")
    .replace(/(?<= )\\\*(?= )/g, "*")
    .replace(/\\\[([^\]\n]*?)\\\](?!\()/g, "[$1]")
    .replace(/\[(https?:\/\/[^\]\s]+)\]\(\1\)/g, "$1");

/** Same words, ignoring formatting only: bullet marker, table padding, blank-line runs, trailing spaces, \r, and _x_ / __x__ written as *x* / **x**. Used by tests to tell "formatting only" from "words changed". */
export const sameWords = (md: string) =>
  md
    .replace(/\r\n?/g, "\n")
    .replace(/ {2,}\n/g, "\\\n")
    .split("\n")
    .map((l) => l.replace(/\s+$/g, "").replace(/^(\s*)[*+] /, "$1- ").replace(/^\|(.*)\|$/, (_m, cells: string) => "|" + cells.split("|").map((c) => c.trim().replace(/^:?-{3,}:?$/, (d) => d.replace(/-+/g, "---"))).join("|") + "|"))
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .replace(/(^|[^\w_])__([^_\n]+)__(?=[^\w_]|$)/g, "$1**$2**")
    .replace(/(^|[^\w_])_([^_\n]+)_(?=[^\w_]|$)/g, "$1*$2*")
    .trim();
