import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { shortUrl, webUrl, type SignalItem } from "./evidence";
import { LINK, LinkedText } from "./LinkedText";

export const NONE = <p className="text-sm text-fg-subtle">None observed</p>;

export function Section({ title, tone, children }: { title: string; tone?: "pink"; children: ReactNode }) {
  return (
    <section className={cn("min-w-0 border-t border-line-subtle px-4 py-3 md:px-6", tone === "pink" && "bg-tag-pink-bg")}>
      <h3 className="mb-1.5 text-xs font-medium text-fg-muted">{title}</h3>
      {children}
    </section>
  );
}

export function Source({ url, label }: { url: unknown; label?: unknown }) {
  const href = webUrl(url);
  if (!href) return label ? <span>{String(label)}</span> : null;
  return (
    <a href={href} target="_blank" rel="noreferrer noopener" className={`break-words ${LINK}`} onClick={(event) => event.stopPropagation()}>
      {label ? String(label) : shortUrl(href)}
    </a>
  );
}

function SignalLine({ item }: { item: SignalItem }) {
  return (
    <li className="min-w-0 text-sm break-words">
      <LinkedText text={item.detail} />
      {item.date ? <span className="text-fg-muted"> · {item.date}</span> : null}
      {item.url ? (
        <>
          {" · "}
          <Source url={item.url} />
        </>
      ) : null}
    </li>
  );
}

export function SignalList({ items, limit }: { items: SignalItem[]; limit?: number }) {
  if (!items.length) return NONE;
  return <ul className="flex flex-col gap-1">{(limit ? items.slice(0, limit) : items).map((item, index) => <SignalLine key={index} item={item} />)}</ul>;
}

export function Fact({ label, children }: { label: string; children: ReactNode }) {
  if (children === null || children === undefined || children === "") return null;
  return (
    <div className="min-w-0 text-sm">
      <dt className="text-xs text-fg-muted">{label}</dt>
      <dd className="break-words text-fg">{typeof children === "string" ? <LinkedText text={children} /> : children}</dd>
    </div>
  );
}
