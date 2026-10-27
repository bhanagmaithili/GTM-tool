import { useState } from "react";
import { Lock, Pencil, Plus, Trash2, X } from "lucide-react";
import { channelOptionsApi } from "../lib/api/events";
import { setSharedChannelOptions, useChannelOptions } from "../lib/useChannelOptions";
import { useToast } from "../lib/ToastContext";

// Editor for the shared marketing channel list. Anyone can rename, add or remove
// channels; the saved list feeds every channel dropdown (deal form, deal drawer,
// Marketing Inbound forms). A channel's key never changes, only its label, so a
// rename updates every record that uses it. Removing only hides it from the
// dropdowns. "Events" and "Other" are fixed — they drive the event dropdown and
// the free-text description.

const FIXED = new Set(["events", "other"]);
type Row = { value: string | null; label: string };

export function ChannelListEditor({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const { options } = useChannelOptions();
  const [rows, setRows] = useState<Row[]>(() => options.filter((o) => !FIXED.has(o.value)).map((o) => ({ value: o.value, label: o.label })));
  const [newName, setNewName] = useState("");
  const [saving, setSaving] = useState(false);

  const addRow = () => {
    const label = newName.trim();
    if (!label) return;
    setRows((r) => [...r, { value: null, label }]);
    setNewName("");
  };

  const save = async () => {
    const cleaned = rows.map((r) => ({ ...r, label: r.label.trim() })).filter((r) => r.label);
    const names = cleaned.map((r) => r.label.toLowerCase());
    const dupe = cleaned.find((r, i) => names.indexOf(r.label.toLowerCase()) !== i);
    if (dupe) { toast.error(`"${dupe.label}" is in the list twice.`, "Can't save"); return; }
    setSaving(true);
    try {
      const res = await channelOptionsApi.save(cleaned.map((r) => (r.value ? { value: r.value, label: r.label } : { label: r.label })));
      setSharedChannelOptions(res.options);
      toast.success("Channel list updated.", "Saved");
      onClose();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save the channel list", "Save failed");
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
            <div style={{ fontSize: 17, fontWeight: 800, color: "#1d2b3c" }}>Edit channel list</div>
            <div style={{ marginTop: 6, fontSize: 13, color: "#5f7390", lineHeight: 1.5 }}>
              Changes apply to every channel dropdown. Renaming a channel renames it everywhere it's used. Removing one only hides it from the dropdowns. Events and Other are fixed.
            </div>
          </div>
          <button type="button" onClick={onClose} disabled={saving} aria-label="Close" style={{ border: "1px solid #e3e9f2", background: "#fff", borderRadius: 10, width: 32, height: 32, cursor: "pointer", display: "grid", placeItems: "center", color: "#5f7390", flexShrink: 0 }}><X size={15} /></button>
        </div>

        <div style={{ marginTop: 14, display: "grid", gap: 8 }}>
          {rows.map((row, i) => (
            <div key={i} style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                value={row.label}
                onChange={(e) => setRows((r) => r.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))}
                style={{ flex: 1, minWidth: 0, height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13.5 }}
              />
              <button
                type="button"
                onClick={() => setRows((r) => r.filter((_, j) => j !== i))}
                aria-label={`Remove ${row.label}`}
                title="Remove from the list"
                style={{ border: "1px solid #e3e9f2", background: "#fff", borderRadius: 10, width: 38, height: 38, cursor: "pointer", display: "grid", placeItems: "center", color: "#b91c1c", flexShrink: 0 }}
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
          {["Other", "Events"].map((label) => (
            <div key={label} style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input value={label} disabled style={{ flex: 1, minWidth: 0, height: 38, border: "1px solid #e8edf4", borderRadius: 10, padding: "0 12px", fontSize: 13.5, background: "#f7f9fc", color: "#7f8fa5" }} />
              <span title="Fixed channel" style={{ width: 38, height: 38, display: "grid", placeItems: "center", color: "#9aa9bd", flexShrink: 0 }}><Lock size={14} /></span>
            </div>
          ))}
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addRow(); } }}
              placeholder="Add a new channel…"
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

/** A small pencil that opens the channel editor. */
export function ChannelListEditButton({ label = false }: { label?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen(true); }}
        title="Edit the channel list"
        aria-label="Edit the channel list"
        style={label
          ? { border: 0, background: "transparent", color: "#175089", fontSize: 12, fontWeight: 700, cursor: "pointer", padding: "4px 0", display: "inline-flex", alignItems: "center", gap: 5 }
          : { border: "1px solid #d9e1ec", background: "#fff", borderRadius: 10, width: 38, height: 38, cursor: "pointer", display: "grid", placeItems: "center", color: "#5f7390", flexShrink: 0 }}
      >
        <Pencil size={label ? 12 : 14} />
        {label ? "Edit channel list" : null}
      </button>
      {open ? <ChannelListEditor onClose={() => setOpen(false)} /> : null}
    </>
  );
}
