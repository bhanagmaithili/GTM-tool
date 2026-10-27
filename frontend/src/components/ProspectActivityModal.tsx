import { useCallback, useEffect, useState } from "react";
import { MessageSquare, X } from "lucide-react";
import { prospectAuditApi, type ProspectAuditEntry } from "../lib/api";
import { useToast } from "../lib/ToastContext";

const colors = {
  border: "#e3e9f2",
  text: "#1d2b3c",
  sub: "#55657a",
  faint: "#7f8fa5",
  primary: "#6fae27",
};

const VIA_LABELS: Record<string, string> = {
  upload: "Upload",
  bulk: "Bulk action",
  assignment: "Assignment",
  marketing: "Marketing Inbound",
  system: "Automatic",
  backfill: "Before the log started",
  app: "App",
};

const ACTION_TONE: Record<string, { bg: string; border: string }> = {
  note: { bg: "#f0f7ff", border: "#d0e8ff" },
  added: { bg: "#f3fbe3", border: "#d5eba8" },
  deleted: { bg: "#fff1f1", border: "#f3c9c9" },
};

function when(iso: string): string {
  const d = new Date(iso.endsWith("Z") ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

interface Props {
  contactId: string;
  contactName: string;
  canAddNote: boolean;
  onClose: () => void;
}

export default function ProspectActivityModal({ contactId, contactName, canAddNote, onClose }: Props) {
  const toast = useToast();
  const [entries, setEntries] = useState<ProspectAuditEntry[] | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    prospectAuditApi
      .list(contactId)
      .then(setEntries)
      .catch(() => setEntries([]));
  }, [contactId]);

  useEffect(() => {
    load();
  }, [load]);

  const save = async () => {
    const text = note.trim();
    if (!text || saving) return;
    setSaving(true);
    try {
      const row = await prospectAuditApi.addNote(contactId, text);
      setEntries((prev) => [row, ...(prev ?? [])]);
      setNote("");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save this note.", "Note not saved");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div
        onClick={onClose}
        style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.28)", backdropFilter: "blur(3px)", zIndex: 100 }}
      />
      <div
        role="dialog"
        aria-label="Prospect Activity"
        style={{
          position: "fixed", top: "50%", left: "50%", transform: "translate(-50%, -50%)", zIndex: 101,
          width: "min(860px, 92vw)", maxHeight: "82vh", background: "#fff", borderRadius: 18,
          boxShadow: "0 20px 60px rgba(15,23,42,0.18)", display: "grid", gridTemplateRows: "auto auto minmax(0,1fr)", overflow: "hidden",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "start", gap: 14, padding: "20px 22px 16px", borderBottom: `1px solid ${colors.border}` }}>
          <div style={{ display: "grid", gap: 6 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, color: colors.text, fontWeight: 800 }}>
              <MessageSquare size={16} color={colors.primary} />
              <span>Prospect Activity{contactName ? ` · ${contactName}` : ""}</span>
            </div>
            <div style={{ color: colors.sub, fontSize: 13, lineHeight: 1.55 }}>
              Who added this prospect, and every change made to it since: edits, assignments, status, tags and notes.
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            style={{ width: 34, height: 34, borderRadius: 10, border: `1px solid ${colors.border}`, background: "#fff", color: colors.sub, display: "grid", placeItems: "center", cursor: "pointer" }}
          >
            <X size={16} />
          </button>
        </div>
        <div style={{ padding: "14px 18px 0", borderBottom: `1px solid ${colors.border}`, background: "#fff" }}>
          <div style={{ display: "flex", gap: 8 }}>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Add a note..."
              rows={2}
              disabled={!canAddNote}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  void save();
                }
              }}
              style={{ flex: 1, resize: "vertical", border: `1px solid ${colors.border}`, borderRadius: 10, padding: "9px 12px", fontSize: 13, color: colors.text, fontFamily: "inherit", outline: "none" }}
            />
            <button
              type="button"
              disabled={!canAddNote || !note.trim() || saving}
              onClick={() => void save()}
              style={{
                padding: "0 16px", borderRadius: 10, border: "none", cursor: note.trim() ? "pointer" : "not-allowed",
                background: note.trim() ? colors.primary : colors.border, color: note.trim() ? "#fff" : colors.faint,
                fontWeight: 700, fontSize: 13, alignSelf: "flex-end", height: 38, flexShrink: 0,
              }}
            >
              {saving ? "..." : "Save"}
            </button>
          </div>
          <div style={{ color: colors.faint, fontSize: 11, padding: "4px 2px 10px" }}>⌘↵ or Ctrl+↵ to save quickly</div>
        </div>
        <div style={{ overflowY: "auto", padding: 18, background: "#fbfdff", display: "grid", gap: 10, alignContent: "start" }}>
          {entries === null ? (
            <div style={{ color: colors.faint, padding: "8px 4px" }}>Loading…</div>
          ) : entries.length === 0 ? (
            <div style={{ color: colors.faint, padding: "8px 4px" }}>No activity captured yet.</div>
          ) : (
            entries.map((entry) => {
              const tone = ACTION_TONE[entry.action] ?? { bg: "#ffffff", border: colors.border };
              const isNote = entry.action === "note";
              return (
                <div key={entry.id} style={{ border: `1px solid ${tone.border}`, background: tone.bg, borderRadius: 14, padding: "12px 14px" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                    <div style={{ color: colors.text, fontWeight: isNote ? 500 : 700, fontSize: isNote ? 13.5 : 13, lineHeight: 1.55, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
                      {entry.summary}
                    </div>
                    <div style={{ color: colors.faint, fontSize: 12 }}>{when(entry.created_at)}</div>
                  </div>
                  <div style={{ color: colors.sub, fontSize: 12.5, marginTop: 4 }}>
                    {isNote ? "Note by" : "By"} {entry.actor_name || "System"}
                    {entry.via && entry.via !== "app" ? ` • ${VIA_LABELS[entry.via] ?? entry.via}` : ""}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </>
  );
}
