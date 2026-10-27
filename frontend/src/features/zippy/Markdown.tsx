import { Building2, CalendarDays, Handshake, UserRound } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";

import type { RecordLink } from "@/shared/api/generated/model";
import { parseMarkdown, type Inline } from "./parseMarkdown";

const ICONS = { deal: Handshake, account: Building2, prospect: UserRound, meeting: CalendarDays } as const;

function RecordChip({ href, record, children }: { href: string; record?: RecordLink; children: ReactNode }) {
  const Icon = record ? ICONS[record.type as keyof typeof ICONS] : null;
  return (
    <Link
      to={href}
      className="inline-flex max-w-full items-baseline gap-1 rounded-[5px] bg-brand-soft px-1 font-medium text-fg no-underline decoration-brand-strong/60 underline-offset-2 hover:underline"
    >
      {Icon ? <Icon aria-hidden className="size-3 shrink-0 translate-y-[1px] text-brand-strong" /> : null}
      <span className="truncate">{children}</span>
    </Link>
  );
}

function Spans({ nodes, records }: { nodes: Inline[]; records: Record<string, RecordLink> }) {
  return (
    <>
      {nodes.map((node, index) => {
        if (node.kind === "text") return <Fragment key={index}>{node.text}</Fragment>;
        if (node.kind === "code")
          return (
            <code key={index} className="rounded bg-surface-overlay px-1 font-mono text-[0.85em]">
              {node.text}
            </code>
          );
        const inner = <Spans nodes={node.children} records={records} />;
        if (node.kind === "bold")
          return (
            <strong key={index} className="font-semibold text-fg">
              {inner}
            </strong>
          );
        if (node.kind === "italic") return <em key={index}>{inner}</em>;
        if (node.href.startsWith("/") && !node.href.startsWith("//")) {
          return (
            <RecordChip key={index} href={node.href} record={records[node.href]}>
              {inner}
            </RecordChip>
          );
        }
        if (/^https?:\/\//.test(node.href)) {
          return (
            <a key={index} href={node.href} target="_blank" rel="noreferrer noopener" className="text-fg underline underline-offset-2 hover:text-brand-strong">
              {inner}
            </a>
          );
        }
        return <Fragment key={index}>{inner}</Fragment>;
      })}
    </>
  );
}

/** An answer, rendered: record links become chips that open the record. */
export function Markdown({ text, records = {} }: { text: string; records?: Record<string, RecordLink> }) {
  return (
    <div className="flex flex-col gap-2 text-sm leading-relaxed text-fg">
      {parseMarkdown(text).map((block, index) => {
        if (block.kind === "h") {
          return (
            <p key={index} className="pt-1 font-semibold text-fg">
              <Spans nodes={block.inline} records={records} />
            </p>
          );
        }
        if (block.kind === "ul" || block.kind === "ol") {
          const List = block.kind === "ul" ? "ul" : "ol";
          return (
            <List
              key={index}
              className={
                block.kind === "ul" ? "flex flex-col gap-1 pl-4 marker:text-brand-strong [list-style:square]" : "flex list-decimal flex-col gap-1 pl-5 marker:text-fg-muted"
              }
            >
              {block.items.map((item, i) => (
                <li key={i} className="pl-0.5">
                  <Spans nodes={item} records={records} />
                </li>
              ))}
            </List>
          );
        }
        if (block.kind === "table") {
          return (
            <div key={index} className="overflow-x-auto rounded-md border border-line">
              <table className="w-full text-xs">
                <thead className="bg-surface-raised text-left text-fg-muted">
                  <tr>
                    {block.head.map((cell, i) => (
                      <th key={i} className="px-2 py-1.5 font-medium">
                        <Spans nodes={cell} records={records} />
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-subtle">
                  {block.rows.map((row, r) => (
                    <tr key={r}>
                      {row.map((cell, i) => (
                        <td key={i} className="px-2 py-1.5 align-top">
                          <Spans nodes={cell} records={records} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        if (block.kind === "code")
          return (
            <pre key={index} className="overflow-x-auto rounded-md bg-surface-overlay p-2 font-mono text-xs">
              {block.text}
            </pre>
          );
        if (block.kind !== "p" && block.kind !== "quote") return null;
        return (
          <p key={index} className={block.kind === "quote" ? "border-l-2 border-brand pl-2 text-fg-muted" : undefined}>
            {block.lines.map((line, i) => (
              <Fragment key={i}>
                {i > 0 ? <br /> : null}
                <Spans nodes={line} records={records} />
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}
