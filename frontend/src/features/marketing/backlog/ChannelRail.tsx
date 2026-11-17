import { ChevronDown } from "lucide-react";
import { useState } from "react";

import { SearchInput, Segmented, Tag } from "@/shared/ui";
import { groupByMotion, toReview, upNext } from "./backlog";
import type { BacklogChannel } from "./backlogApi";

export type RailView = "mine" | "all";

/** The channel list: grouped by motion, searchable, with two counts per channel (to review, amber; up next, green). On a phone it folds behind the picked channel's name. */
export function ChannelRail({ channels, selectedId, view, onView, query, onQuery, showParked, onShowParked, hasParked, onPick }: { channels: BacklogChannel[]; selectedId: string | undefined; view: RailView; onView: (v: RailView) => void; query: string; onQuery: (q: string) => void; showParked: boolean; onShowParked: (on: boolean) => void; hasParked: boolean; onPick: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const picked = channels.find((c) => c.id === selectedId);
  return (
    <nav aria-label="Channels" className="flex w-full shrink-0 flex-col gap-3 md:w-72">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-center justify-between rounded-md border border-line-subtle bg-surface px-3 py-2 text-left text-sm md:hidden">
        <span className="min-w-0 truncate">Channel: {picked?.name ?? "none"}</span>
        <ChevronDown className="size-4" />
      </button>
      <div className={`${open ? "flex" : "hidden"} flex-col gap-3 md:flex`}>
        <Segmented label="Channels shown" options={[{ value: "mine", label: "My channels" }, { value: "all", label: "All" }]} value={view} onChange={onView} />
        <SearchInput value={query} onChange={onQuery} placeholder="Search channels" aria-label="Search channels" />
        {hasParked ? (
          <label className="flex items-center gap-2 text-xs text-fg-muted">
            <input type="checkbox" checked={showParked} onChange={(e) => onShowParked(e.target.checked)} /> Show parked channels
          </label>
        ) : null}
        {channels.length === 0 ? <p className="text-sm text-fg-muted">{view === "mine" ? "No channel is yours yet. Switch to All to read the others." : "No channel matches."}</p> : null}
        {groupByMotion(channels).map((g) => (
          <section key={g.motion} aria-label={g.motion} className="flex flex-col gap-1">
            <h3 className="px-1 text-xs font-medium tracking-wide text-fg-muted uppercase">{g.motion}</h3>
            <ul className="flex flex-col gap-1">
              {g.channels.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    aria-current={c.id === selectedId ? "true" : undefined}
                    onClick={() => {
                      onPick(c.id);
                      setOpen(false);
                    }}
                    className={`flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none ${c.id === selectedId ? "border-accent bg-surface-raised font-medium" : "border-transparent hover:bg-surface-raised"}`}
                  >
                    <span className="min-w-0 break-words">{c.name}{c.parked ? <span className="text-fg-muted"> (parked)</span> : null}</span>
                    <span className="flex shrink-0 gap-1">
                      <Tag color="amber" aria-label={`${toReview(c)} to review`}>{toReview(c)}</Tag>
                      <Tag color="green" aria-label={`${upNext(c)} up next`}>{upNext(c)}</Tag>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </nav>
  );
}
