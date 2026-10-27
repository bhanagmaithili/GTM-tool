import { useState } from "react";
import { Pencil, Plus, Trash2, X } from "lucide-react";
import { eventOptionsApi } from "../lib/api/events";
import { setSharedEventOptions, useEventOptions } from "../lib/useEventOptions";
import { useToast } from "../lib/ToastContext";

// Editor for the shared event list. Anyone can rename, add or remove events;
// the saved list feeds every event dropdown. Renames also carry through to the
// records that use the old name; a removed event is only hidden from dropdowns.

type Row = { orig: string | null; name: string };

export function EventListEditor({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const current = useEventOptions();
  const [rows, setRows] = useState<Row[]>(() => current.map((name) => ({ orig: name, name })));
  const [newName, setNewName] = useState("");
  const [saving, setSaving] = useState(false);

  const addRow = () => {
    const name = newName.trim();
    if (!name) return;
    setRows((r) => [...r, { orig: null, name }]);
    setNewName("");
  };

  const save = async () => {
    const cleaned = rows.map((r) => ({ ...r, name: r.name.trim() })).filter((r) => r.name);
    const names = cleaned.map((r) => r.name);
    if (names.length === 0) { toast.error("Keep at least one event in the list.", "Can't save"); return; }
    const dupes = names.filter((n, i) => names.findIndex((m) => m.toLowerCase() === n.toLowerCase()) !== i);
    if (dupes.length) { toast.error(`"${dupes[0]}" is in the list twice.`, "Can't save"); return; }
    const renames = cleaned
      .filter((r) => r.orig && r.orig !== r.name)
      .map((r) => ({ from_name: r.orig as string, to_name: r.name }));
    setSaving(true);
    try {
      const res = await eventOptionsApi.save(names, renames);
      setSharedEventOptions(res.options);
      toast.success(
        renames.length && res.renamed_records > 0
          ? `Event list updated. ${res.renamed_records} existing record${res.renamed_records === 1 ? "" : "s"} renamed to match.`
          : "Event list updated.",
        "Saved",
      );
      onClose();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save the event list", "Save failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      onClick={(e) => { e.stopPropagation(); if (!saving) onClose(); }}
      style={{ position: "fixed", inset: 0, zIndex: 140, background: "rgba(15,26,42,0.45)", display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{ width: "min(480px, 100%)", maxHeight: "86vh", overflow: "auto", background: "#fff", borderRadius: 16, padding: "22px 24px", boxShadow: "0 24px 60px rgba(15,23,42,0.25)", textAlign: "left" }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div style={{ fontSize: 17, fontWeight: 800, color: "#1d2b3c" }}>Edit event list</div>
            <div style={{ marginTop: 6, fontSize: 13, color: "#5f7390", lineHeight: 1.5 }}>
              Changes apply to every event dropdown. Renaming an event also renames it on deals, marketing accounts and prospects that already use it. Removing one only hides it from the dropdowns.
            </div>
          </div>
          <button type="button" onClick={onClose} disabled={saving} aria-label="Close" style={{ border: "1px solid #e3e9f2", background: "#fff", borderRadius: 10, width: 32, height: 32, cursor: "pointer", display: "grid", placeItems: "center", color: "#5f7390", flexShrink: 0 }}><X size={15} /></button>
        </div>

        <div style={{ marginTop: 14, display: "grid", gap: 8 }}>
          {rows.map((row, i) => (
            <div key={i} style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                value={row.name}
                onChange={(e) => setRows((r) => r.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
                style={{ flex: 1, minWidth: 0, height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13.5 }}
              />
              <button
                type="button"
                onClick={() => setRows((r) => r.filter((_, j) => j !== i))}
                aria-label={`Remove ${row.name}`}
                title="Remove from the list"
                style={{ border: "1px solid #e3e9f2", background: "#fff", borderRadius: 10, width: 38, height: 38, cursor: "pointer", display: "grid", placeItems: "center", color: "#b91c1c", flexShrink: 0 }}
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addRow(); } }}
              placeholder="Add a new event…"
              style={{ flex: 1, minWidth: 0, height: 38, border: "1px dashed #c4d0e0", borderRadius: 10, padding: "0 12px", fontSize: 13.5 }}
            />
            <button type="button" className="crm-button soft" onClick={addRow} disabled={!newName.trim()}><Plus size={14} /> Add</button>
          </div>
        </div>

        <div style={{ marginTop: 18, display: "flex", justifyContent: "flex-end", gap: 10 }}>
          <button type="button" className="crm-button soft" onClick={onClose} disabled={saving}>Cancel</button>
          <button type="button" className="crm-button primary" onClick={() => void save()} disabled={saving}>{saving ? "Saving…" : "Save"}</button>
        </div>
      </div>
    </div>
  );
}

/** A small pencil that opens the editor. */
export function EventListEditButton({ label = false }: { label?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen(true); }}
        title="Edit the event list"
        aria-label="Edit the event list"
        style={label
          ? { border: 0, background: "transparent", color: "#175089", fontSize: 12, fontWeight: 700, cursor: "pointer", padding: "4px 0", display: "inline-flex", alignItems: "center", gap: 5 }
          : { border: "1px solid #d9e1ec", background: "#fff", borderRadius: 10, width: 38, height: 38, cursor: "pointer", display: "grid", placeItems: "center", color: "#5f7390", flexShrink: 0 }}
      >
        <Pencil size={label ? 12 : 14} />
        {label ? "Edit event list" : null}
      </button>
      {open ? <EventListEditor onClose={() => setOpen(false)} /> : null}
    </>
  );
}

/** Event dropdown with the pencil beside it. Keeps a saved value that is no
 *  longer in the list (e.g. a typed channel) selectable so it isn't lost. */
export default function EventSelect({
  value,
  onChange,
  placeholder = "Select an event",
  style,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  style?: React.CSSProperties;
}) {
  const options = useEventOptions();
  const list = value && !options.includes(value) ? [value, ...options] : options;
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={{ flex: 1, minWidth: 0, ...style }}
      >
        <option value="">{placeholder}</option>
        {list.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
      <EventListEditButton />
    </div>
  );
}
