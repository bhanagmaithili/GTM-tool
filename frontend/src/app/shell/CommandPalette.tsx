import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  BriefcaseBusiness,
  Building2,
  CalendarDays,
  CheckSquare,
  FileText,
  Moon,
  Repeat,
  Search,
  Sparkles,
  Sun,
  User,
  type LucideIcon,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { globalSearch } from "@/shared/api/legacy";
import { useDebounced } from "@/shared/lib/useDebounced";
import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { asWorkspace, useWorkingIn } from "@/shared/session/workspace";
import { useTheme } from "@/shared/session/theme";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandLoading,
  Kbd,
  Spinner,
} from "@/shared/ui";
import { SECTIONS } from "@/features/settings/sections";
import { canOpenSection } from "@/features/settings/settingsAccess";
import { searchSettings, settingsUrl } from "@/features/settings/settingsSearch";
import { useDataSettings } from "@/features/settings/useDataSettings";
import { useZippy } from "@/features/zippy/context";
import { useMarketingMenu } from "./useMarketingMenu";
import { MORE_PAGES, createActionsFor, navFor, preferRebuilt } from "./nav";

function iconFor(kind: string): LucideIcon {
  const k = kind.toLowerCase();
  if (k.includes("deal") || k.includes("opportunit")) return BriefcaseBusiness;
  if (k.includes("compan") || k.includes("account")) return Building2;
  if (k.includes("contact") || k.includes("prospect") || k.includes("person") || k.includes("lead")) return User;
  if (k.includes("meeting")) return CalendarDays;
  if (k.includes("task")) return CheckSquare;
  if (k.includes("sequence")) return Repeat;
  return FileText;
}

function matches(label: string, query: string) {
  return !query || label.toLowerCase().includes(query.toLowerCase());
}

/** ⌘K: jump to any page, create anything, or search every record. */
export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const navigate = useNavigate();
  const { data: me } = useMe();
  const zippy = useZippy();
  const [theme, setTheme] = useTheme();
  const [query, setQuery] = useState("");
  const term = useDebounced(query.trim(), 200);
  const workspace = useWorkingIn(asWorkspace(me?.home_workspace));
  const marketingMenu = useMarketingMenu(workspace);
  const search = useQuery({
    // The results are the workspace's own, so switching workspace asks again.
    queryKey: ["shell", "search", workspace, term],
    queryFn: ({ signal }) => globalSearch(term, signal),
    enabled: open && term.length >= 2 && !term.startsWith("/"),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const close = (next: boolean) => {
    onOpenChange(next);
    if (!next) setQuery("");
  };
  const go = (to: string) => {
    close(false);
    navigate(to);
  };

  const q = query.trim();
  // "/alias": only settings, found by section, sub-section and setting name. No records are searched; the settings that live in
  // data (fields, alert rules, stages, prompts) come from the calls the Settings pages make.
  const slash = q.startsWith("/");
  const settingsQuery = q.slice(1).trim();
  const openSections = useMemo(() => (me ? SECTIONS.filter((section) => canOpenSection(section, me.is_admin && !me.view_only, me.capabilities)) : []), [me]);
  const dataSettings = useDataSettings(openSections, slash);
  const settingHits = slash && me ? searchSettings(openSections, settingsQuery, 30, dataSettings, Boolean(me.is_admin && !me.view_only)) : [];
  const visible = navFor((capability) => meCan(me, capability), workspace, me?.role, marketingMenu);
  const pages = slash ? [] : [...visible.flatMap((group) => group.items), ...MORE_PAGES].filter((item) => matches(item.label, q));
  const creates = slash ? [] : createActionsFor(Boolean(me?.is_admin)).filter((action) => matches(`New ${action.label}`, q));
  // Searching until the answer for what's typed has arrived: while the pause after typing runs, while a request is out, and
  // after a failed one nothing is claimed either way. "Nothing matches" only follows an answer (P0, 5 Nov: it showed beside
  // "Searching…" for ten seconds).
  const askZippy = matches("Ask Zippy dark light theme", q);
  const waiting = !slash && q.length >= 2 && (term !== q || search.isFetching);
  // Nothing at all matched what was typed, and the server has answered: offer the settings search instead of a dead end.
  const toSettings = (text: string) => setQuery(`/${text}`);
  const sections = !slash && term.length >= 2 ? (search.data?.sections ?? []).filter((section) => section.items.length) : [];

  const offer = !slash && q !== "" && !waiting && !search.isError && !sections.length && !pages.length && !creates.length && !askZippy;

  return (
    <CommandDialog open={open} onOpenChange={close} label="Search and commands" shouldFilter={false}>
      <CommandInput
        value={query}
        onValueChange={setQuery}
        placeholder="Search accounts, prospects, deals… or type / to find a setting"
        trailing={search.isFetching ? <Spinner className="size-3.5" /> : <Kbd>Esc</Kbd>}
      />
      <CommandList>
        {waiting ? <CommandLoading className="px-3 py-2 text-sm text-fg-muted">Searching…</CommandLoading> : null}
        {!waiting && search.isError ? <p className="px-3 py-2 text-sm text-fg-muted">The search didn’t answer. Type again to retry.</p> : null}
        {waiting || search.isError ? null : offer ? (
          <p className="px-3 pt-6 pb-2 text-center text-sm text-fg-muted">{`Nothing matches “${q}”`}</p>
        ) : (
          <CommandEmpty>{slash ? `No setting matches “${settingsQuery}”` : q ? `Nothing matches “${q}”` : "Type to search"}</CommandEmpty>
        )}
        {offer ? (
          <CommandGroup>
            <CommandItem value="offer:settings" onSelect={() => toSettings(q)}>
              <Search /> Search settings for “{q}”
            </CommandItem>
          </CommandGroup>
        ) : null}
        {slash && settingHits.length ? (
          <CommandGroup heading="Settings">
            {settingHits.map((hit) => (
              <CommandItem key={hit.key} value={`setting:${hit.key}`} onSelect={() => go(settingsUrl(hit))}>
                <hit.section.icon />
                <span className="min-w-0 truncate">{hit.title}</span>
                <span className="min-w-0 truncate text-xs text-fg-muted">{[hit.kind === "section" ? hit.help : hit.section.label, hit.kind === "row" ? hit.card : undefined].filter(Boolean).join(" › ")}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        ) : null}
        {sections.map((section) => (
          <CommandGroup key={section.key} heading={section.label}>
            {section.items.slice(0, 6).map((hit) => {
              const Icon = iconFor(hit.kind || section.key);
              return (
                <CommandItem key={`${section.key}:${hit.id}`} value={`${section.key}:${hit.id}`} onSelect={() => go(preferRebuilt(hit.link))}>
                  <Icon />
                  <span className="min-w-0 truncate">{hit.title}</span>
                  {hit.subtitle ? <span className="min-w-0 truncate text-xs text-fg-muted">{hit.subtitle}</span> : null}
                  {hit.meta ? <span className="ml-auto shrink-0 text-xs text-fg-subtle">{hit.meta}</span> : null}
                </CommandItem>
              );
            })}
          </CommandGroup>
        ))}
        {pages.length ? (
          <CommandGroup heading="Go to">
            {pages.map((item) => (
              <CommandItem key={item.to} value={`go:${item.label}`} onSelect={() => go(item.to)}>
                <item.icon />
                {item.label}
              </CommandItem>
            ))}
          </CommandGroup>
        ) : null}
        {creates.length ? (
          <CommandGroup heading="Create">
            {creates.map((action) => (
              <CommandItem key={action.to} value={`new:${action.label}`} onSelect={() => go(action.to)}>
                <action.icon />
                New {action.label.toLowerCase()}
                <span className="truncate text-xs text-fg-muted">{action.hint}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        ) : null}
        {!slash && askZippy ? (
          <CommandGroup heading="Actions">
            {matches("Ask Zippy", q) ? (
              <CommandItem
                value="action:zippy"
                onSelect={() => {
                  close(false);
                  zippy.setOpen(true);
                }}
              >
                <Sparkles /> Ask Zippy
              </CommandItem>
            ) : null}
            {matches("dark light theme mode", q) ? (
              <CommandItem value="action:theme" onSelect={() => setTheme(theme === "dark" ? "light" : "dark")}>
                {theme === "dark" ? <Sun /> : <Moon />} Switch to {theme === "dark" ? "light" : "dark"} mode
              </CommandItem>
            ) : null}
          </CommandGroup>
        ) : null}
      </CommandList>
      <div className="flex items-center gap-1.5 border-t border-line px-3.5 py-2 text-xs text-fg-muted">
        {slash ? (
          <span>
            Searching settings. Delete the <Kbd>/</Kbd> to search everything.
          </span>
        ) : (
          <button type="button" onClick={() => toSettings(q)} className="inline-flex items-center gap-1.5 rounded text-left hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            Press <Kbd>/</Kbd> to search settings
          </button>
        )}
      </div>
    </CommandDialog>
  );
}
