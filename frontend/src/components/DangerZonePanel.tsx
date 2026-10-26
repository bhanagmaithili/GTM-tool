import { useState } from "react";
import { AlertTriangle, Loader2 } from "lucide-react";
import { accountSourcingApi } from "../lib/api";
import { humanizeEnum } from "../lib/labels";

type ResetScope = "account-sourcing" | "workspace";

type ResetAction = {
  scope: ResetScope;
  title: string;
  phrase: string;
  description: string;
};

// Both wipes are permanent (no Trash), so each one asks for its own phrase —
// a different phrase per action keeps muscle memory from carrying over.
const RESET_ACTIONS: ResetAction[] = [
  {
    scope: "account-sourcing",
    title: "Clear Account Sourcing",
    phrase: "CLEAR ACCOUNT SOURCING",
    description:
      "Permanently deletes every account that came from an Account Sourcing import — with its prospects, deals, activities, meetings, signals and custom demos — and all import batches. Accounts added by hand stay.",
  },
  {
    scope: "workspace",
    title: "Clear Workspace",
    phrase: "CLEAR WORKSPACE",
    description:
      "Permanently deletes all accounts, prospects, deals, meetings, tasks, activities, signals, custom demos, battlecards and import batches for the whole team. Users and settings stay.",
  },
];

function confirmPhraseMatches(typed: string, phrase: string): boolean {
  return typed.trim() === phrase;
}

/**
 * Admin-only data wipes. These used to sit in the Account Sourcing "More"
 * menu next to everyday exports, one mis-click and a browser confirm() away
 * from deleting the team's data; here each needs its phrase typed first.
 */
export default function DangerZonePanel() {
  const [typed, setTyped] = useState<Record<ResetScope, string>>({ "account-sourcing": "", workspace: "" });
  const [running, setRunning] = useState<ResetScope | "">("");
  const [result, setResult] = useState<{ scope: ResetScope; summary: Record<string, number> } | null>(null);
  const [error, setError] = useState<{ scope: ResetScope; message: string } | null>(null);

  const run = async (action: ResetAction) => {
    if (running || !confirmPhraseMatches(typed[action.scope], action.phrase)) return;
    setRunning(action.scope);
    setResult(null);
    setError(null);
    try {
      const response = await accountSourcingApi.resetData(action.scope);
      setResult({ scope: action.scope, summary: response.summary });
      setTyped((prev) => ({ ...prev, [action.scope]: "" }));
    } catch (err) {
      setError({ scope: action.scope, message: err instanceof Error ? err.message : `${action.title} failed` });
    } finally {
      setRunning("");
    }
  };

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div>
        <div className="crm-chip" style={{ marginBottom: 12, background: "#fdecec", color: "#b42336", borderColor: "#f3c7cd" }}>
          <AlertTriangle size={14} />
          Danger zone
        </div>
        <h3 style={{ fontSize: 15, fontWeight: 700, color: "#142335", marginBottom: 4 }}>Wipe CRM data</h3>
        <p className="crm-muted" style={{ maxWidth: 760, lineHeight: 1.7 }}>
          These actions delete data for everyone and can't be undone — deleted rows don't go to Trash. Type the phrase shown to enable each one.
        </p>
      </div>

      {RESET_ACTIONS.map((action) => {
        const value = typed[action.scope];
        const ready = confirmPhraseMatches(value, action.phrase);
        const inputId = `danger-zone-${action.scope}`;
        return (
          <div
            key={action.scope}
            style={{ border: "1px solid #f3c7cd", borderRadius: 14, background: "#fff", padding: "14px 16px", display: "grid", gap: 10 }}
          >
            <div>
              <div style={{ fontSize: 14, fontWeight: 700, color: "#b42336" }}>{action.title}</div>
              <p className="crm-muted" style={{ margin: "4px 0 0", fontSize: 13, lineHeight: 1.6 }}>{action.description}</p>
            </div>
            <label htmlFor={inputId} style={{ fontSize: 12.5, color: "#4d6178" }}>
              Type <strong style={{ color: "#142335", userSelect: "all" }}>{action.phrase}</strong> to confirm
            </label>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <input
                id={inputId}
                value={value}
                onChange={(e) => setTyped((prev) => ({ ...prev, [action.scope]: e.target.value }))}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void run(action);
                }}
                autoComplete="off"
                spellCheck={false}
                disabled={Boolean(running)}
                style={{ flex: "1 1 240px", minWidth: 0, height: 36, padding: "0 10px", fontSize: 13 }}
              />
              <button
                type="button"
                className="crm-button"
                onClick={() => void run(action)}
                disabled={!ready || Boolean(running)}
                style={{
                  background: ready ? "#b42336" : "#f6f8fb",
                  color: ready ? "#fff" : "#9aa8b7",
                  borderColor: ready ? "#b42336" : "#e3e9f2",
                  cursor: ready && !running ? "pointer" : "not-allowed",
                }}
              >
                {running === action.scope ? <Loader2 size={14} className="animate-spin" /> : <AlertTriangle size={14} />}
                {action.title}
              </button>
            </div>
            {error?.scope === action.scope ? (
              <div role="alert" style={{ border: "1px solid #f3c7cd", background: "#fdecec", color: "#b42336", borderRadius: 10, padding: "8px 12px", fontSize: 13 }}>
                {error.message}
              </div>
            ) : null}
            {result?.scope === action.scope ? (
              <div role="status" style={{ border: "1px solid #cbe8d5", background: "#eaf8ef", color: "#1f7a47", borderRadius: 10, padding: "8px 12px", fontSize: 13 }}>
                {action.title} finished.{" "}
                {Object.entries(result.summary).map(([key, count]) => `${humanizeEnum(key)}: ${count}`).join(" · ")}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
