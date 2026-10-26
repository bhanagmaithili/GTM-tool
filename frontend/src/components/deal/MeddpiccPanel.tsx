import type { CSSProperties } from "react";
import { Loader2, Sparkles } from "lucide-react";
import type { DealQualification, MeddpiccFieldDetail } from "../../types";
import { formatDate } from "../../lib/utils";

/**
 * The deal drawer's MEDDPICC tab: score summary, Flag Matrix and the eight
 * dimension cards. Split out of DealDetailDrawer.tsx and lazy-loaded by it,
 * so opening a deal does not download this until the tab is opened.
 */

// Hidden for now — frontend-only, backend endpoint stays intact for a later re-enable.
const SHOW_MEDDPICC_AUTO_FILL = false;

// Keys must match the stage-gate fields in Pipeline.tsx (STAGE_QUALIFICATION_GATES).
const MEDDPICC_DIMENSIONS = [
  { key: "metrics", label: "Metrics", desc: "Quantified business impact of solving the problem" },
  { key: "economic_buyer", label: "Economic Buyer", desc: "Person with veto power and budget authority" },
  { key: "decision_criteria", label: "Decision Criteria", desc: "Technical, business, and legal requirements" },
  { key: "decision_process", label: "Decision Process", desc: "Steps, timeline, and approvals needed to close" },
  { key: "paper_process", label: "Paper Process", desc: "Legal, procurement, and security review steps" },
  { key: "identify_pain", label: "Identify Pain", desc: "The core business pain driving urgency" },
  { key: "champion", label: "Champion", desc: "Internal advocate who sells when you're not there" },
  { key: "competition", label: "Competition", desc: "Alternatives being evaluated, including status quo" },
] as const;

const MEDDPICC_LEVEL_LABELS = ["Not Started", "Identified", "Validated", "Confirmed"] as const;
const MEDDPICC_LEVEL_COLORS = ["#94a3b8", "#f59e0b", "#3b82f6", "#22c55e"] as const;

function formatMeddpiccChangeReason(value?: string) {
  return value ? value.replace(/_/g, " ") : "";
}

// ── MEDDPICC Scorecard Panel ────────────────────────────────────────────────

type FlagColor = "green" | "yellow" | "red";
type ForecastCategory = "commit" | "best_case" | "pipeline";

const FLAG_PALETTE: Record<FlagColor, { dot: string; bg: string; border: string; fg: string; label: string }> = {
  green: { dot: "#22c55e", bg: "#ecfdf3", border: "#bbf7d0", fg: "#15803d", label: "GREEN" },
  yellow: { dot: "#f59e0b", bg: "#fffbeb", border: "#fde68a", fg: "#92400e", label: "YELLOW" },
  red: { dot: "#ef4444", bg: "#fef2f2", border: "#fecaca", fg: "#991b1b", label: "RED" },
};

const FORECAST_META: Record<ForecastCategory, { label: string; sub: string; color: string; bg: string; border: string }> = {
  commit: {
    label: "Commit",
    sub: "Every element defensible with evidence",
    color: "#15803d",
    bg: "#ecfdf3",
    border: "#bbf7d0",
  },
  best_case: {
    label: "Best Case",
    sub: "Yellows need an action + date to move to Green",
    color: "#92400e",
    bg: "#fffbeb",
    border: "#fde68a",
  },
  pipeline: {
    label: "Pipeline only",
    sub: "Reds are known gaps — resolve them or disqualify",
    color: "#991b1b",
    bg: "#fef2f2",
    border: "#fecaca",
  },
};

// Translate stored MEDDPICC level (0-3) into a flag color when the backend
// hasn't supplied one (older cached payloads).
function deriveFlagFromLevel(level: number): FlagColor {
  if (level <= 0) return "red";
  if (level >= 3) return "green";
  return "yellow";
}

export default function MeddpiccPanel({
  qualification,
  flags,
  forecastCategory,
  flagCounts,
  flagBlockers,
  flagYellows,
  autoFilling,
  onAutoFill,
  onSetLevel,
  onSaveNotes,
}: {
  qualification?: DealQualification;
  flags?: Record<string, "green" | "yellow" | "red">;
  forecastCategory?: ForecastCategory;
  flagCounts?: { green?: number; yellow?: number; red?: number };
  flagBlockers?: string[];
  flagYellows?: string[];
  autoFilling: boolean;
  onAutoFill: () => Promise<void>;
  /** The drawer builds the write from its freshest copy of the deal. */
  onSetLevel: (key: string, level: number) => Promise<void>;
  /** Called on every notes blur; unchanged notes send nothing. */
  onSaveNotes: (key: string, notes: string) => Promise<void>;
}) {
  const meddpicc = (qualification?.meddpicc ?? {}) as Record<string, number>;
  const meddpiccDetails = qualification?.meddpicc_details ?? {};
  const aiDimensions = qualification?.meddpicc_ai?.dimensions ?? {};
  const aiGeneratedAt = qualification?.meddpicc_ai?.generated_at;
  const aiSignals = qualification?.meddpicc_ai?.signals_used;

  // Only the dimension that changed goes up — the drawer merges it into the
  // latest qualification, not into this render's (possibly stale) copy.
  const handleChange = (key: string, value: number) => {
    void onSetLevel(key, value);
  };

  const handleNotesSave = (key: string, notes: string) => {
    void onSaveNotes(key, notes);
  };

  // A dimension's level only counts toward the score if it has actual
  // captured evidence behind it — same standard the Flag Matrix requires
  // before calling something Green. Otherwise a "Confirmed" with no notes
  // could hit 100% here while the Flag Matrix still calls it Yellow.
  const hasEvidence = (key: string) => Boolean((meddpiccDetails[key]?.notes ?? "").trim());
  const total = MEDDPICC_DIMENSIONS.reduce((sum, d) => sum + (hasEvidence(d.key) ? (meddpicc[d.key] ?? 0) : 0), 0);
  const filled = MEDDPICC_DIMENSIONS.filter((d) => (meddpicc[d.key] ?? 0) > 0 && hasEvidence(d.key)).length;
  const pct = filled > 0 ? Math.round((total / 24) * 100) : 0;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      {/* Score summary bar */}
      <div style={{
        display: "flex", alignItems: "center", gap: 16,
        padding: "16px 20px", borderRadius: 14,
        background: "linear-gradient(135deg, #f8fafc 0%, #f3fbe3 100%)",
        border: "1px solid #e2eaf2",
      }}>
        <div style={{
          width: 52, height: 52, borderRadius: "50%", display: "flex", alignItems: "center", justifyContent: "center",
          fontSize: 18, fontWeight: 800,
          background: pct >= 75 ? "#dcfce7" : pct >= 50 ? "#fef9c3" : pct > 0 ? "#fef2f2" : "#f1f5f9",
          color: pct >= 75 ? "#166534" : pct >= 50 ? "#854d0e" : pct > 0 ? "#991b1b" : "#94a3b8",
          border: `2px solid ${pct >= 75 ? "#bbf7d0" : pct >= 50 ? "#fde68a" : pct > 0 ? "#fecaca" : "#e2e8f0"}`,
        }}>
          {total > 0 ? total : "—"}
        </div>
        <div>
          <div style={{ fontSize: 14, fontWeight: 700, color: "#1f2d3d" }}>
            MEDDPICC Score
          </div>
          <div style={{ fontSize: 12, color: "#6b7f96", marginTop: 2 }}>
            {filled}/8 dimensions scored · {total}/24 points
          </div>
          {aiGeneratedAt && (
            <div style={{ fontSize: 11, color: "#7a8ca1", marginTop: 6 }}>
              Beacon AI used {aiSignals?.contacts ?? 0} contacts and {aiSignals?.activities ?? 0} recent signals to draft this score.
            </div>
          )}
        </div>
        {SHOW_MEDDPICC_AUTO_FILL && (
          <div style={{ marginLeft: "auto" }}>
            <button
              type="button"
              onClick={() => void onAutoFill()}
              disabled={autoFilling}
              style={{
                height: 36,
                padding: "0 14px",
                borderRadius: 10,
                border: "1px solid #ffc8b4",
                background: autoFilling ? "#fff7f2" : "#f3fbe3",
                color: "#4d7c0f",
                fontSize: 12,
                fontWeight: 800,
                cursor: autoFilling ? "default" : "pointer",
                display: "inline-flex",
                alignItems: "center",
                gap: 7,
              }}
            >
              {autoFilling ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />}
              {autoFilling ? "Refreshing..." : "Auto-fill with Beacon AI"}
            </button>
          </div>
        )}
      </div>

      {/* Flag Matrix — forecast-call rubric */}
      <FlagMatrixCard
        meddpicc={meddpicc}
        flags={flags}
        forecastCategory={forecastCategory}
        flagCounts={flagCounts}
        flagBlockers={flagBlockers}
        flagYellows={flagYellows}
      />

      {/* Dimension cards */}
      {MEDDPICC_DIMENSIONS.map((dim) => {
        const val = meddpicc[dim.key] ?? 0;
        const aiMeta = aiDimensions[dim.key];
        const detail = meddpiccDetails[dim.key] as MeddpiccFieldDetail | undefined;
        return (
          <div key={dim.key} style={{
            padding: "14px 18px", borderRadius: 12,
            border: "1px solid #e8eef5", background: "#fff",
          }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 6 }}>
              <div>
                <span style={{ fontSize: 13, fontWeight: 700, color: "#1f2d3d" }}>
                  {dim.label}
                </span>
                <span style={{
                  marginLeft: 8, fontSize: 11, fontWeight: 600,
                  padding: "2px 7px", borderRadius: 5,
                  background: `${MEDDPICC_LEVEL_COLORS[val]}18`,
                  color: MEDDPICC_LEVEL_COLORS[val],
                }}>
                  {MEDDPICC_LEVEL_LABELS[val]}
                </span>
              </div>
            </div>
            <div style={{ fontSize: 11, color: "#7a8ca1", marginBottom: 10 }}>
              {dim.desc}
            </div>
            {(detail?.summary || detail?.contact?.name || detail?.tags?.length || detail?.entities?.length) && (
              <div style={{
                marginBottom: 12,
                padding: "10px 12px",
                borderRadius: 10,
                background: "#fffaf5",
                border: "1px solid #fde8d8",
                display: "flex",
                flexDirection: "column",
                gap: 6,
              }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <span style={{
                    fontSize: 11,
                    fontWeight: 800,
                    padding: "2px 8px",
                    borderRadius: 999,
                    background: "#ffe8de",
                    color: "#b45309",
                  }}>
                    Captured detail
                  </span>
                  {detail?.change_reason && (
                    <span style={{ fontSize: 11, color: "#3f6212", fontWeight: 700 }}>
                      {formatMeddpiccChangeReason(detail.change_reason)}
                    </span>
                  )}
                  {detail?.updated_at && (
                    <span style={{ fontSize: 11, color: "#7a8ca1" }}>
                      Updated {formatDate(detail.updated_at)}
                    </span>
                  )}
                </div>
                {detail?.summary && (
                  <div style={{ fontSize: 12, color: "#364152", lineHeight: 1.6 }}>
                    {detail.summary}
                  </div>
                )}
                {detail?.contact?.name && (
                  <div style={{ fontSize: 11, color: "#55687d" }}>
                    Stakeholder: {detail.contact.name}{detail.contact.title ? ` · ${detail.contact.title}` : ""}
                  </div>
                )}
                {detail?.entities && detail.entities.length > 0 && (
                  <div style={{ fontSize: 11, color: "#55687d" }}>
                    Named: {detail.entities.join(", ")}
                  </div>
                )}
                {detail?.tags && detail.tags.length > 0 && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {detail.tags.map((tag) => (
                      <span
                        key={tag}
                        style={{
                          fontSize: 11,
                          fontWeight: 700,
                          padding: "2px 7px",
                          borderRadius: 999,
                          background: "#fff",
                          color: "#3f6212",
                          border: "1px solid #fed7aa",
                        }}
                      >
                        {tag.replace(/_/g, " ")}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
            {aiMeta?.reason && (
              <div style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                flexWrap: "wrap",
                marginBottom: 12,
                padding: "9px 10px",
                borderRadius: 10,
                background: "#f8fafc",
                border: "1px solid #e7eef6",
              }}>
                <span style={{
                  fontSize: 11,
                  fontWeight: 800,
                  padding: "2px 8px",
                  borderRadius: 999,
                  background: "#f3fbe3",
                  color: "#3555c4",
                }}>
                  Beacon AI
                </span>
                {aiMeta.confidence && (
                  <span style={{
                    fontSize: 11,
                    fontWeight: 800,
                    padding: "2px 8px",
                    borderRadius: 999,
                    background: aiMeta.confidence === "high" ? "#e8fbf1" : aiMeta.confidence === "medium" ? "#fff8df" : "#f3f4f6",
                    color: aiMeta.confidence === "high" ? "#18794e" : aiMeta.confidence === "medium" ? "#946200" : "#667085",
                  }}>
                    {aiMeta.confidence} confidence
                  </span>
                )}
                <span style={{ fontSize: 11, color: "#55687d", lineHeight: 1.6 }}>
                  {aiMeta.reason}
                </span>
              </div>
            )}
            {/* Level selector buttons */}
            <div style={{ display: "flex", gap: 6 }}>
              {MEDDPICC_LEVEL_LABELS.map((label, idx) => (
                <button
                  key={idx}
                  onClick={() => handleChange(dim.key, idx)}
                  style={{
                    flex: 1, padding: "6px 0", borderRadius: 8, fontSize: 11, fontWeight: 600,
                    cursor: "pointer", transition: "all 0.15s",
                    border: idx === val ? `2px solid ${MEDDPICC_LEVEL_COLORS[idx]}` : "1px solid #e2e8f0",
                    background: idx === val ? `${MEDDPICC_LEVEL_COLORS[idx]}14` : "#fff",
                    color: idx === val ? MEDDPICC_LEVEL_COLORS[idx] : "#94a3b8",
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            <div style={{ marginTop: 12 }}>
              <label style={{ display: "block", fontSize: 11, fontWeight: 800, color: "#6b7f96", marginBottom: 6 }}>
                Rep notes and evidence
              </label>
              <textarea
                key={`${dim.key}-${detail?.updated_at ?? "empty"}`}
                defaultValue={detail?.notes ?? ""}
                onBlur={(event) => handleNotesSave(dim.key, event.target.value)}
                placeholder={`Add notes for ${dim.label}: who/what did we identify, and what evidence supports it?`}
                rows={3}
                style={{
                  width: "100%",
                  borderRadius: 10,
                  border: "1px solid #dbe6f2",
                  background: "#fbfdff",
                  color: "#2d4258",
                  padding: "10px 12px",
                  fontSize: 12.5,
                  lineHeight: 1.5,
                  fontFamily: "inherit",
                  resize: "vertical",
                  outline: "none",
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Flag Matrix Card ────────────────────────────────────────────────────────
//
// Renders the deal review rubric described in the GTM playbook: each of the 8
// MEDDPICC elements gets a Green / Yellow / Red flag. The Green/Yellow/Red
// labels are derived server-side (see app/services/deal_flags.py) and fall
// back to a level-based mapping when the backend hasn't supplied them yet.

function FlagMatrixCard({
  meddpicc,
  flags,
  forecastCategory,
  flagCounts,
  flagBlockers,
  flagYellows,
}: {
  meddpicc: Record<string, number>;
  flags?: Record<string, "green" | "yellow" | "red">;
  forecastCategory?: ForecastCategory;
  flagCounts?: { green?: number; yellow?: number; red?: number };
  flagBlockers?: string[];
  flagYellows?: string[];
}) {
  const rows = MEDDPICC_DIMENSIONS.map((dim) => {
    const flag = (flags?.[dim.key] ?? deriveFlagFromLevel(meddpicc[dim.key] ?? 0)) as FlagColor;
    return { ...dim, flag };
  });

  // Forecast bucket header — when the backend hasn't sent one, derive it.
  const greens = flagCounts?.green ?? rows.filter((r) => r.flag === "green").length;
  const yellows = flagCounts?.yellow ?? rows.filter((r) => r.flag === "yellow").length;
  const reds = flagCounts?.red ?? rows.filter((r) => r.flag === "red").length;
  const bucket: ForecastCategory =
    forecastCategory ?? (reds > 0 ? "pipeline" : yellows === 0 ? "commit" : "best_case");
  const bucketMeta = FORECAST_META[bucket];

  return (
    <div
      style={{
        border: `1px solid ${bucketMeta.border}`,
        borderRadius: 14,
        overflow: "hidden",
        background: "#fff",
      }}
    >
      {/* Header — forecast bucket + counts */}
      <div
        style={{
          padding: "14px 18px",
          background: bucketMeta.bg,
          borderBottom: `1px solid ${bucketMeta.border}`,
          display: "flex",
          alignItems: "center",
          gap: 14,
          flexWrap: "wrap",
        }}
      >
        <div>
          <div style={{ fontSize: 11, fontWeight: 800, color: bucketMeta.color, letterSpacing: 0.6 }}>
            FORECAST CATEGORY
          </div>
          <div style={{ fontSize: 18, fontWeight: 800, color: bucketMeta.color, marginTop: 2 }}>
            {bucketMeta.label}
          </div>
          <div style={{ fontSize: 11, color: "#55687d", marginTop: 2 }}>{bucketMeta.sub}</div>
        </div>
        <div style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
          <FlagCountChip color="green" count={greens} />
          <FlagCountChip color="yellow" count={yellows} />
          <FlagCountChip color="red" count={reds} />
        </div>
      </div>

      {/* Matrix table */}
      <div style={{ padding: "12px 18px" }}>
        <div style={{ fontSize: 13, fontWeight: 800, color: "#1f2d3d", marginBottom: 8 }}>
          Flag Matrix
        </div>
        <div style={{ fontSize: 11, color: "#7a8ca1", marginBottom: 12, lineHeight: 1.6 }}>
          Use this on every deal review. Green = proven with written or recorded evidence. Yellow = assumed but
          not validated — needs a specific action and date. Red = missing or unknown.
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "minmax(140px, 1fr) repeat(3, 1fr)", gap: 0, border: "1px solid #e8eef5", borderRadius: 10, overflow: "hidden" }}>
          {/* Column headers */}
          <div style={cellStyle({ header: true })}>Element</div>
          <div style={cellStyle({ header: true, color: FLAG_PALETTE.green.fg, bg: FLAG_PALETTE.green.bg })}>● GREEN</div>
          <div style={cellStyle({ header: true, color: FLAG_PALETTE.yellow.fg, bg: FLAG_PALETTE.yellow.bg })}>● YELLOW</div>
          <div style={cellStyle({ header: true, color: FLAG_PALETTE.red.fg, bg: FLAG_PALETTE.red.bg })}>● RED</div>

          {rows.map((row) => (
            <FlagRow key={row.key} label={row.label} flag={row.flag} />
          ))}
        </div>

        {/* Action prompts */}
        {(flagBlockers?.length || flagYellows?.length) ? (
          <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 6 }}>
            {flagBlockers && flagBlockers.length > 0 && (
              <div style={{ fontSize: 11, color: "#991b1b" }}>
                <b>Reds to resolve:</b> {flagBlockers.join(", ")}
              </div>
            )}
            {flagYellows && flagYellows.length > 0 && (
              <div style={{ fontSize: 11, color: "#92400e" }}>
                <b>Yellows needing action + date:</b> {flagYellows.join(", ")}
              </div>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function FlagCountChip({ color, count }: { color: FlagColor; count: number }) {
  const p = FLAG_PALETTE[color];
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "4px 10px",
        borderRadius: 999,
        background: p.bg,
        border: `1px solid ${p.border}`,
        color: p.fg,
        fontSize: 11,
        fontWeight: 800,
      }}
    >
      <span style={{ width: 8, height: 8, borderRadius: "50%", background: p.dot }} />
      {count} {p.label}
    </span>
  );
}

function FlagRow({ label, flag }: { label: string; flag: FlagColor }) {
  const cells: FlagColor[] = ["green", "yellow", "red"];
  return (
    <>
      <div style={cellStyle({ label: true })}>{label}</div>
      {cells.map((cellColor) => {
        const active = cellColor === flag;
        const p = FLAG_PALETTE[cellColor];
        return (
          <div
            key={cellColor}
            style={cellStyle({
              bg: active ? p.bg : "#fff",
              color: active ? p.fg : "#cbd5e1",
              border: active ? `2px solid ${p.dot}` : undefined,
            })}
          >
            {active ? (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 11, fontWeight: 800 }}>
                <span style={{ width: 10, height: 10, borderRadius: "50%", background: p.dot }} />
                Current
              </span>
            ) : (
              <span style={{ fontSize: 16, opacity: 0.35 }}>○</span>
            )}
          </div>
        );
      })}
    </>
  );
}

function cellStyle({
  header,
  label,
  bg,
  color,
  border,
}: {
  header?: boolean;
  label?: boolean;
  bg?: string;
  color?: string;
  border?: string;
}): CSSProperties {
  return {
    padding: header ? "8px 10px" : "10px 12px",
    background: bg ?? (header ? "#f8fafc" : label ? "#fbfdff" : "#fff"),
    color: color ?? (header ? "#475569" : "#1f2d3d"),
    fontSize: header ? 10 : 12,
    fontWeight: header ? 800 : label ? 700 : 500,
    letterSpacing: header ? 0.4 : 0,
    borderBottom: "1px solid #eef2f7",
    borderRight: "1px solid #eef2f7",
    display: "flex",
    alignItems: "center",
    justifyContent: header || !label ? "center" : "flex-start",
    minHeight: header ? 32 : 44,
    outline: border,
    outlineOffset: -2,
  };
}
