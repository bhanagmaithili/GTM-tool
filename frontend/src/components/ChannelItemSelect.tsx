import { useState } from "react";
import { Pencil, Plus, Trash2, X } from "lucide-react";
import { channelItemsApi } from "../lib/api/events";
import { setSharedChannelOptions, useChannelOptions } from "../lib/useChannelOptions";
import { useToast } from "../lib/ToastContext";

// The second dropdown for a channel (campaign, placement, …): each channel has
// its own editable option list, edited with the pencil beside the dropdown.
// Renaming an option renames it on every lead and deal that uses it; removing
// one only hides it from the dropdown.

type Row = { orig: string | null; name: string };

function ItemsEditor({ channelKey, channelLabel, onClose }: { channelKey: string; channelLabel: string; onClose: () => void }) {
  const toast = useToast();
  const { options } = useChannelOptions();
  const current = options.find((o) => o.value === channelKey)?.items ?? [];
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
    const dupe = names.find((n, i) => names.findIndex((m) => m.toLowerCase() === n.toLowerCase()) !== i);
    if (dupe) { toast.error(`"${dupe}" is in the list twice.`, "Can't save"); return; }
    const renames = cleaned.filter((r) => r.orig && r.orig !== r.name).map((r) => ({ from_name: r.orig as string, to_name: r.name }));
    setSaving(true);
    try {
      const res = await channelItemsApi.save(channelKey, names, renames);
      setSharedChannelOptions(res.options);
      toast.success("Options updated.", "Saved");
      onClose();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save the options", "Save failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      onClick={(e) => { e.stopPropagation(); if (!saving) onClose(); }}
      style={{ position: "fixed", inset: 0, zIndex: 150, background: "rgba(15,26,42,0.45)", display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}
    >
      <div onClick={(e) => e.stopPropagation()} style={{ width: "min(480px, 100%)", maxHeight: "86vh", overflow: "auto", background: "#fff", borderRadius: 16, padding: "22px 24px", boxShadow: "0 24px 60px rgba(15,23,42,0.25)", textAlign: "left" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div style={{ fontSize: 17, fontWeight: 800, color: "#1d2b3c" }}>Edit {channelLabel} options</div>
            <div style={{ marginTop: 6, fontSize: 13, color: "#5f7390", lineHeight: 1.5 }}>
              These are the choices shown after picking {channelLabel}. Renaming one also renames it on leads and deals that already use it. Removing one only hides it from the dropdown.
            </div>
          </div>
          <button type="button" onClick={onClose} disabled={saving} aria-label="Close" style={{ border: "1px solid #e3e9f2", background: "#fff", borderRadius: 10, width: 32, height: 32, cursor: "pointer", display: "grid", placeItems: "center", color: "#5f7390", flexShrink: 0 }}><X size={15} /></button>
        </div>
        <div style={{ marginTop: 14, display: "grid", gap: 8 }}>
          {rows.map((row, i) => (
            <div key={i} style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input value={row.name} onChange={(e) => setRows((r) => r.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} style={{ flex: 1, minWidth: 0, height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13.5 }} />
              <button type="button" onClick={() => setRows((r) => r.filter((_, j) => j !== i))} aria-label={`Remove ${row.name}`} title="Remove from the list" style={{ border: "1px solid #e3e9f2", background: "#fff", borderRadius: 10, width: 38, height: 38, cursor: "pointer", display: "grid", placeItems: "center", color: "#b91c1c", flexShrink: 0 }}><Trash2 size={14} /></button>
            </div>
          ))}
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
            <input value={newName} onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addRow(); } }} placeholder="Add a new option…" style={{ flex: 1, minWidth: 0, height: 38, border: "1px dashed #c4d0e0", borderRadius: 10, padding: "0 12px", fontSize: 13.5 }} />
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

/** Dropdown of a channel's own options, with the pencil beside it. */
export default function ChannelItemSelect({
  channelKey,
  value,
  onChange,
  style,
}: {
  channelKey: string;
  value: string;
  onChange: (value: string) => void;
  style?: React.CSSProperties;
}) {
  const { options, labelFor } = useChannelOptions();
  const [editing, setEditing] = useState(false);
  const items = options.find((o) => o.value === channelKey)?.items ?? [];
  // A saved value that was later removed from the list stays selectable.
  const list = value && !items.includes(value) ? [value, ...items] : items;
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
      <select value={value} onChange={(e) => onChange(e.target.value)} style={{ flex: 1, minWidth: 0, ...style }}>
        <option value="">{list.length ? "Select an option" : "No options yet (optional) — use the pencil to add one"}</option>
        {list.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
      <button
        type="button"
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); setEditing(true); }}
        title={`Edit ${labelFor(channelKey)} options`}
        aria-label={`Edit ${labelFor(channelKey)} options`}
        style={{ border: "1px solid #d9e1ec", background: "#fff", borderRadius: 10, width: 38, height: 38, cursor: "pointer", display: "grid", placeItems: "center", color: "#5f7390", flexShrink: 0 }}
      >
        <Pencil size={14} />
      </button>
      {editing ? <ItemsEditor channelKey={channelKey} channelLabel={labelFor(channelKey)} onClose={() => setEditing(false)} /> : null}
    </div>
  );
}
