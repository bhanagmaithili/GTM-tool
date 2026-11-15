import { useState } from "react";

import { useInspectLibraryLink } from "@/shared/api/generated/library/library";
import type { ItemFields, LibraryItem, LibraryStage, PicklistOption } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useDebounced } from "@/shared/lib/useDebounced";
import { Button, Dialog, Field, Input, MultiSelect, Select, Switch, Textarea } from "@/shared/ui";
import { KINDS } from "./kinds";
import { Thumbnail } from "./Thumbnail";
import type { useLibraryActions } from "./useLibrary";

interface Draft {
  url: string;
  title: string;
  category: string;
  description: string;
  stages: string[];
  tags: string;
  internal: boolean;
  pinned: boolean;
  thumbnail: string;
  scope: Scope;
  motion: string;
}

type Scope = "sales" | "partner" | "shared";

const LINK = /^https?:\/\/\S+\.\S+/i;
const internalFor = (categories: PicklistOption[], value: string) => Boolean(categories.find((option) => option.value === value)?.flags?.internal);

function initial(item: LibraryItem | null, categories: PicklistOption[], stages: LibraryStage[], fallback: { category: string | null; stages: string[] }, workspace: "sales" | "partner"): Draft {
  if (item) {
    // A stage removed from the pipeline since: it can't be picked or seen here, and the server refuses to save it.
    const known = new Set(stages.map((stage) => stage.id));
    return {
      url: item.url,
      title: item.title,
      category: item.category,
      description: item.description ?? "",
      stages: item.stages.filter((id) => known.has(id)),
      tags: item.tags.join(", "),
      internal: item.internal,
      pinned: item.pinned,
      thumbnail: "",
      scope: item.scope,
      motion: item.motion ?? "",
    };
  }
  const category = fallback.category ?? categories[0]?.value ?? "";
  return { url: "", title: "", category, description: "", stages: fallback.stages, tags: "", internal: internalFor(categories, category), pinned: false, thumbnail: "", scope: workspace === "partner" ? "partner" : "sales", motion: "" };
}

/** Add an item by pasting its link, or edit one. Anyone on the team can, as in the classic Data room. */
export function ItemForm({
  item,
  categories,
  stages,
  fallback,
  canShare = false,
  workspace = "sales",
  save,
  onClose,
  onSaved,
}: {
  item: LibraryItem | null;
  categories: PicklistOption[];
  stages: LibraryStage[];
  fallback: { category: string | null; stages: string[] };
  /** Whether to offer Who sees it and Motion: only people who work in Partnerships too. */
  canShare?: boolean;
  workspace?: "sales" | "partner";
  save: ReturnType<typeof useLibraryActions>["save"];
  onClose: () => void;
  onSaved?: (item: LibraryItem) => void;
}) {
  const [draft, setDraft] = useState<Draft>(() => initial(item, categories, stages, fallback, workspace));
  const [touched, setTouched] = useState({ category: Boolean(item), internal: Boolean(item) });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const patch = (change: Partial<Draft>) => setDraft((current) => ({ ...current, ...change }));
  const url = useDebounced(draft.url.trim(), 350);
  const link = useInspectLibraryLink({ url }, { query: { enabled: LINK.test(url), staleTime: Infinity } });
  const info = LINK.test(draft.url.trim()) ? link.data : undefined;
  const suggested = info?.category && !touched.category && info.category !== draft.category ? info.category : null;
  if (suggested) patch({ category: suggested, ...(touched.internal ? {} : { internal: internalFor(categories, suggested) }) });

  const submit = async () => {
    setBusy(true);
    setErrors({});
    const body = {
      url: draft.url.trim(),
      title: draft.title.trim(),
      category: draft.category,
      description: draft.description.trim() || null,
      stages: draft.stages,
      tags: draft.tags
        .split(",")
        .map((tag) => tag.trim())
        .filter(Boolean),
      internal: draft.internal,
      pinned: draft.pinned,
      ...(canShare ? { scope: draft.scope, motion: (draft.motion || null) as ItemFields["motion"] } : {}),
      ...(draft.thumbnail.trim() || !item ? { thumbnail_url: draft.thumbnail.trim() || null } : {}),
    };
    try {
      // Saved first: `onSaved?.(await save())` would skip the save itself when nobody passes onSaved.
      const saved = await save(item?.id ?? null, body);
      onSaved?.(saved);
      onClose();
    } catch (error) {
      const fields = isApiError(error) ? error.fieldErrors : [];
      const byField = Object.fromEntries(fields.map((f) => [String(f.loc[f.loc.length - 1]), f.msg.replace(/^Value error, /, "")]));
      setErrors(Object.keys(byField).length ? byField : { form: isApiError(error) ? error.message : "That didn't save. Try again." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={item ? "Edit item" : "Add to the Data room"}
      description={item ? undefined : "Paste a link from Google Docs, Slides, Sheets or Drive, YouTube, Loom or any web page."}
      className="w-[min(34rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || !draft.url.trim() || !draft.title.trim()} onClick={() => void submit()}>
            {busy ? "Saving…" : item ? "Save" : "Add"}
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3.5"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {errors.form ? <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{errors.form}</p> : null}
        <Field label="Link" error={errors.url}>
          <Input value={draft.url} onChange={(event) => patch({ url: event.target.value })} placeholder="https://docs.google.com/presentation/d/…" autoFocus={!item} />
        </Field>
        {info ? (
          <div className="-mt-1.5 flex items-center gap-2.5 rounded-md border border-line-subtle bg-surface-raised p-1.5">
            <Thumbnail kind={info.kind} src={draft.thumbnail.trim() || info.thumbnail_url} className="h-10 w-16 rounded" iconClassName="size-4" />
            <p className="text-xs text-fg-muted">
              <span className="font-medium text-fg">{KINDS[info.kind].label}.</span> {info.preview_url ? "It previews right in the Data room." : "It opens in a new tab."}
            </p>
          </div>
        ) : null}
        <Field label="Title" error={errors.title}>
          <Input value={draft.title} onChange={(event) => patch({ title: event.target.value })} placeholder="Beacon vs Rocketlane battlecard" />
        </Field>
        <div className="grid gap-3.5 sm:grid-cols-2">
          <Field label="Category" error={errors.category}>
            <Select
              value={draft.category}
              onChange={(event) => {
                setTouched((t) => ({ ...t, category: true }));
                patch({ category: event.target.value, ...(touched.internal ? {} : { internal: internalFor(categories, event.target.value) }) });
              }}
            >
              {categories.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-medium text-fg">For deals at</span>
            <MultiSelect
              label="Stages"
              options={stages.map((stage) => ({ value: stage.id, label: stage.label }))}
              value={draft.stages}
              onChange={(next) => patch({ stages: next })}
            />
          </div>
        </div>
        {canShare ? (
          <div className="grid gap-3.5 sm:grid-cols-2">
            <Field label="Who sees it" hint={draft.motion ? "The motion decides it." : "Both means Sales and Partnerships."}>
              <Select value={draft.motion ? (["M3", "M5"].includes(draft.motion) ? "partner" : "sales") : draft.scope} disabled={Boolean(draft.motion)} onChange={(event) => patch({ scope: event.target.value as Scope })}>
                <option value="sales">Sales</option>
                <option value="partner">Partnerships</option>
                <option value="shared">Both</option>
              </Select>
            </Field>
            <Field label="Motion" hint="M3 and M5 are for Partnerships.">
              <Select value={draft.motion} onChange={(event) => patch({ motion: event.target.value })}>
                <option value="">No motion</option>
                {["M1", "M2", "M3", "M4", "M5"].map((motion) => (
                  <option key={motion} value={motion}>
                    {motion}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        ) : null}
        <Field label="What it's for" hint="When to use it, and who it's for." error={errors.description}>
          <Textarea value={draft.description} onChange={(event) => patch({ description: event.target.value })} rows={2} />
        </Field>
        <Field label="Tags" hint="Comma-separated: a competitor, persona or industry." error={errors.tags}>
          <Input value={draft.tags} onChange={(event) => patch({ tags: event.target.value })} placeholder="Rocketlane, CFO, Insurance" />
        </Field>
        <label className="flex items-start justify-between gap-3 text-sm">
          <span>
            <span className="font-medium text-fg">Internal only</span>
            <span className="block text-xs text-fg-muted">Never sent to customers. Zippy leaves it out of their emails.</span>
          </span>
          <Switch
            checked={draft.internal}
            label="Internal only"
            onChange={(internal) => {
              setTouched((t) => ({ ...t, internal: true }));
              patch({ internal });
            }}
          />
        </label>
        <label className="flex items-center justify-between gap-3 text-sm">
          <span className="font-medium text-fg">Pin to the top</span>
          <Switch checked={draft.pinned} label="Pin to the top" onChange={(pinned) => patch({ pinned })} />
        </label>
        <Field
          label="Picture (optional)"
          hint={item?.thumbnail_url ? "Leave empty to keep the current one." : "A link to an image. Drive files get one on their own."}
          error={errors.thumbnail_url}
        >
          <Input value={draft.thumbnail} onChange={(event) => patch({ thumbnail: event.target.value })} placeholder="https://…" />
        </Field>
      </form>
    </Dialog>
  );
}
