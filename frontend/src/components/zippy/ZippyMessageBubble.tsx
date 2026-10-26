import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { ZippyMessage } from "../../lib/api";
import type { ZippyPendingAction } from "../../lib/api/integrations";
import { isExternalHref, safeHref } from "../../lib/safeHref";

// Backend base URL — we concatenate it with the relative zippy_outputs URL
// the server returns so artifact links resolve against the API host, not the
// Vite dev server.
const API_BASE = import.meta.env.VITE_API_URL || "";

// Render a single chat turn. Matches the Beacon chatbot widget pattern:
//   - AI:   small avatar on the left + white card + timestamp at the bottom right
//   - User: dark bubble right-aligned + timestamp inside
// The markdown renderer is intentionally simple — we render bold / italic /
// code / links and split double-newlines into paragraphs.
// Field → emoji icon for the deal-update confirmation card.
const DEAL_FIELD_ICONS: Record<string, string> = {
  next_step: "📝",
  next_step_due_at: "📅",
  stage: "🔄",
  close_reason: "🏁",
  value: "💰",
  close_date_est: "📆",
  description: "📄",
  tags: "🏷️",
};

// Older conversations carry a confirm_deal_update / confirm_task_create JSON
// block that the model typed into message.content (the old "ask, then write"
// flow). Strip it from what the user sees; there is nothing to confirm —
// today's proposals arrive as pending_action artifacts with real buttons.
//
// Claude writes it as a single JSON object, either pretty-printed or
// compact. We need greedy brace-balanced extraction because the object
// contains nested arrays (proposed_changes), which means a non-greedy
// regex stops at the wrong closing brace.
function extractArtifact(content: string): {
  artifact: unknown | null;
  cleanText: string;
} {
  // Quick pre-check — skip the expensive scan if neither type is present.
  if (
    !content.includes('"confirm_deal_update"') &&
    !content.includes('"confirm_task_create"')
  ) {
    return { artifact: null, cleanText: content };
  }

  // Walk the string to find the outermost { ... } that contains one of
  // our known type strings. Handles nested braces/brackets correctly.
  const start = content.indexOf("{");
  if (start === -1) return { artifact: null, cleanText: content };

  let depth = 0;
  let end = -1;
  for (let i = start; i < content.length; i++) {
    if (content[i] === "{") depth++;
    else if (content[i] === "}") {
      depth--;
      if (depth === 0) {
        end = i;
        break;
      }
    }
  }

  if (end === -1) return { artifact: null, cleanText: content };

  const candidate = content.slice(start, end + 1);
  try {
    const artifact = JSON.parse(candidate);
    if (
      artifact?.type === "confirm_deal_update" ||
      artifact?.type === "confirm_task_create"
    ) {
      // Also strip any ```json ... ``` code-fence wrapper that Claude emits
      // around the JSON block so it doesn't leak into the displayed text.
      let cleanText = (content.slice(0, start) + content.slice(end + 1)).trim();
      cleanText = cleanText
        .replace(/```json\s*/gi, "")
        .replace(/```\s*/g, "")
        .trim();
      return { artifact, cleanText };
    }
  } catch {
    // Not valid JSON — fall through.
  }
  return { artifact: null, cleanText: content };
}

// Pretty-print a task due date: "Today, 18:00" / "Tomorrow, 09:00" /
// "07 Jun 2026, 09:00". Falls back to the raw string if unparseable.
function formatTaskDue(iso: string): string {
  if (!iso) return "No due date";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const time = d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const now = new Date();
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();
  const tomorrow = new Date(now);
  tomorrow.setDate(now.getDate() + 1);
  if (sameDay(d, now)) return `Today, ${time}`;
  if (sameDay(d, tomorrow)) return `Tomorrow, ${time}`;
  const date = d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
  return `${date}, ${time}`;
}

type ActionHandler = (messageId: string, actionId: string) => Promise<void>;

interface FileArtifact {
  type?: string;
  url: string;
  drive_url?: string;
  filename?: string;
  summary?: string;
}

export function ZippyMessageBubble({
  message,
  onConfirmAction,
  onCancelAction,
}: {
  message: ZippyMessage;
  onConfirmAction?: ActionHandler;
  onCancelAction?: ActionHandler;
}) {
  const isUser = message.role === "user";
  const timestamp = formatClock(message.created_at);

  // File-style artifacts (have a url) render as link chips; Zippy's proposed
  // changes (pending_action) render as Confirm / Cancel cards.
  const allArtifacts = (message.artifacts ?? []) as unknown as Array<Record<string, unknown> | null>;
  const fileArtifacts = allArtifacts.filter((a): a is Record<string, unknown> & FileArtifact =>
    Boolean(a && typeof a.url === "string" && a.url),
  );
  const pendingActions = allArtifacts.filter(
    (a): a is Record<string, unknown> & ZippyPendingAction => a?.type === "pending_action",
  );

  const displayText = !isUser ? extractArtifact(message.content ?? "").cleanText : message.content ?? "";

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div
          className="max-w-[78%] rounded-2xl rounded-br-sm bg-stone-900 text-white shadow-sm"
          style={{ padding: "10px 14px", fontSize: 15, lineHeight: 1.55 }}
        >
          <AssistantContent content={displayText} />
          {timestamp && (
            <div
              className="text-right text-stone-300"
              style={{ marginTop: 4, fontSize: 12 }}
            >
              {timestamp}
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start" style={{ gap: 10 }}>
      <div className="mt-0.5 flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-violet-600 to-fuchsia-500 text-white shadow-sm">
        <svg viewBox="0 0 24 24" fill="currentColor" className="h-3.5 w-3.5">
          <path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z" />
        </svg>
      </div>
      <div
        className="min-w-0 max-w-[88%] flex-1 rounded-2xl rounded-tl-sm border border-stone-200 bg-white text-stone-800 shadow-sm"
        style={{ padding: "14px 18px", fontSize: 15, lineHeight: 1.65 }}
      >
        <AssistantContent content={displayText} />

        {fileArtifacts.length > 0 && (
          <div className="mt-3 flex w-full min-w-0 flex-col gap-2 border-t border-stone-100 pt-3">
            {fileArtifacts.map((artifact) => (
              <a
                key={artifact.url}
                // Prefer the absolute Google Docs link when the doc has been
                // uploaded — that's the editable canonical artifact. Fall back
                // to the local /zippy_outputs/ path (which needs the API_BASE
                // prefix) only if upload failed. Without this guard, gluing
                // API_BASE in front of an absolute https:// URL produces a
                // mangled href that Chrome rejects as about:blank#blocked.
                href={safeHref(artifact.drive_url) ?? safeHref(`${API_BASE}${artifact.url}`)}
                target="_blank"
                rel="noreferrer"
                className="group rounded-lg border border-violet-200 bg-violet-50/60 transition hover:border-violet-400 hover:bg-violet-50"
                // Defensive inline layout — Tailwind classes alone weren't
                // holding the chip inside its parent on long filenames; the
                // file icon and "Open" link were spilling past the chip's
                // right edge. Inline `box-sizing: border-box` + explicit
                // `width: 100%` + `overflow: hidden` guarantee the chip
                // can never exceed its container regardless of how narrow
                // the assistant bubble gets.
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 10,
                  width: "100%",
                  maxWidth: "100%",
                  minWidth: 0,
                  boxSizing: "border-box",
                  padding: "10px 14px",
                  overflow: "hidden",
                }}
              >
                <span
                  className="text-violet-600"
                  style={{
                    flex: "0 0 auto",
                    display: "inline-flex",
                    alignItems: "center",
                  }}
                >
                  <svg viewBox="0 0 20 20" fill="currentColor" className="h-4 w-4">
                    <path d="M4 4a2 2 0 012-2h5.586A2 2 0 0113 2.586L16.414 6A2 2 0 0117 7.414V16a2 2 0 01-2 2H6a2 2 0 01-2-2V4zm7 0v3a1 1 0 001 1h3" />
                  </svg>
                </span>
                <div
                  style={{
                    flex: "1 1 auto",
                    minWidth: 0,
                    overflow: "hidden",
                  }}
                >
                  <div
                    className="font-medium text-violet-900"
                    style={{
                      fontSize: 14,
                      whiteSpace: "nowrap",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                    }}
                  >
                    {artifact.filename}
                  </div>
                  <div
                    className="text-violet-700/80"
                    style={{
                      fontSize: 13,
                      marginTop: 2,
                      whiteSpace: "nowrap",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                    }}
                  >
                    {artifact.summary}
                  </div>
                </div>
                <span
                  className="font-medium text-violet-600 group-hover:underline"
                  style={{
                    fontSize: 13,
                    flex: "0 0 auto",
                    whiteSpace: "nowrap",
                  }}
                >
                  Open
                </span>
              </a>
            ))}
          </div>
        )}

        {pendingActions.map((action) => (
          <ZippyActionCard
            key={action.action_id}
            action={action}
            onConfirm={onConfirmAction ? () => onConfirmAction(message.id, action.action_id) : undefined}
            onCancel={onCancelAction ? () => onCancelAction(message.id, action.action_id) : undefined}
          />
        ))}

        {timestamp && (
          <div
            className="text-right text-stone-400"
            style={{ marginTop: 6, fontSize: 12 }}
          >
            {timestamp}
          </div>
        )}
      </div>
    </div>
  );
}


function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.length ? value.join(", ") : "—";
  return String(value);
}


// A change Zippy proposed. Nothing has been written: Confirm applies it on
// the server, Cancel dismisses it. The status comes back from the server, so
// reloading the chat shows what happened to each card.
function ZippyActionCard({
  action,
  onConfirm,
  onCancel,
}: {
  action: ZippyPendingAction;
  onConfirm?: () => Promise<void>;
  onCancel?: () => Promise<void>;
}) {
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const isDeal = action.kind === "deal_update";

  async function run(kind: "confirm" | "cancel", handler?: () => Promise<void>) {
    if (!handler || busy) return;
    setBusy(kind);
    setError(null);
    try {
      await handler();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(null);
    }
  }

  const rows: { icon: string; label: string; value: ReactNode }[] = isDeal
    ? (action.changes ?? []).map((change) => ({
        icon: DEAL_FIELD_ICONS[change.field] || "•",
        label: change.label || change.field,
        value: (
          <>
            {change.from !== undefined && change.from !== null && change.from !== "" && (
              <span className="text-stone-400 line-through" style={{ marginRight: 6 }}>
                {displayValue(change.from)}
              </span>
            )}
            {displayValue(change.value)}
          </>
        ),
      }))
    : [
        { icon: "📋", label: "Title", value: action.title },
        {
          icon: "🔗",
          label: "Linked to",
          value: `${action.entity_name ?? ""}${action.entity_type ? ` (${action.entity_type})` : ""}`,
        },
        { icon: "📅", label: "Due", value: formatTaskDue(action.due_at ?? "") },
        { icon: "⚡", label: "Priority", value: action.priority || "medium" },
        ...(action.description ? [{ icon: "📄", label: "Notes", value: action.description }] : []),
      ];

  const dealLink = typeof action.result?.deal_link === "string" ? action.result.deal_link : undefined;

  return (
    <div
      className="rounded-xl border border-stone-200 bg-stone-50"
      style={{ padding: "12px 14px", marginTop: 10 }}
    >
      <div className="font-semibold text-stone-800" style={{ fontSize: 13.5, marginBottom: 8 }}>
        {isDeal ? `Update ${action.deal_name || "deal"}` : "New task"}
      </div>
      <div
        className="flex flex-col border-t border-stone-200"
        style={{ paddingTop: 8, gap: 6 }}
      >
        {rows.map((row, i) => (
          <div key={i} className="flex items-baseline text-stone-700" style={{ fontSize: 13, gap: 6 }}>
            <span aria-hidden="true">{row.icon}</span>
            <span className="text-stone-500">{row.label}</span>
            <span className="text-stone-400" aria-hidden="true">→</span>
            <span className="min-w-0 break-words font-medium text-stone-800">{row.value}</span>
          </div>
        ))}
      </div>

      <div style={{ marginTop: 12 }}>
        {action.status === "pending" && (
          <div className="flex" style={{ gap: 8 }}>
            <button
              type="button"
              onClick={() => void run("confirm", onConfirm)}
              disabled={!onConfirm || busy !== null}
              className="flex-1 rounded-lg bg-violet-600 font-medium text-white transition hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-60"
              style={{ padding: "9px 12px", fontSize: 13.5 }}
            >
              {busy === "confirm" ? "Applying…" : isDeal ? "Confirm update" : "Create task"}
            </button>
            <button
              type="button"
              onClick={() => void run("cancel", onCancel)}
              disabled={!onCancel || busy !== null}
              className="rounded-lg border border-stone-300 bg-white font-medium text-stone-700 transition hover:bg-stone-100 disabled:cursor-not-allowed disabled:opacity-60"
              style={{ padding: "9px 14px", fontSize: 13.5 }}
            >
              Cancel
            </button>
          </div>
        )}
        {action.status === "applying" && (
          <div className="text-stone-500" style={{ fontSize: 13 }}>Applying…</div>
        )}
        {action.status === "applied" && (
          <div className="flex items-center text-emerald-700" style={{ fontSize: 13, gap: 8 }}>
            <span>✓ {isDeal ? "Deal updated" : "Task created"}</span>
            {dealLink && safeHref(dealLink) && (
              <Link to={safeHref(dealLink) as string} className="text-violet-600 hover:underline">
                Open deal
              </Link>
            )}
          </div>
        )}
        {action.status === "cancelled" && (
          <div className="text-stone-500" style={{ fontSize: 13 }}>Cancelled — nothing was changed.</div>
        )}
        {action.status === "failed" && (
          <div className="text-red-700" style={{ fontSize: 13 }}>
            Not applied{action.error ? `: ${action.error}` : "."}
          </div>
        )}
        {error && (
          <div className="text-red-700" style={{ fontSize: 12.5, marginTop: 6 }}>{error}</div>
        )}
      </div>
    </div>
  );
}


function AssistantContent({ content }: { content: string }) {
  // Real markdown-ish rendering: paragraphs on blank lines, "- " collected
  // into proper <ul>, ### → bold heading, inline bold/italic/code/md-links.
  const blocks = parseBlocks(content);
  return (
    <div className="flex flex-col break-words" style={{ gap: 10 }}>
      {blocks.map((b, i) => {
        const isFirst = i === 0;
        if (b.type === "list") {
          return (
            <ul
              key={i}
              className="list-disc marker:text-stone-400"
              style={{ marginLeft: 18, display: "flex", flexDirection: "column", gap: 6 }}
            >
              {b.items.map((line, j) => (
                <li key={j}>{renderInline(line)}</li>
              ))}
            </ul>
          );
        }
        if (b.type === "heading") {
          return (
            <p
              key={i}
              className="font-semibold text-stone-900"
              style={{ marginTop: isFirst ? 0 : 6, fontSize: 15.5 }}
            >
              {renderInline(b.text)}
            </p>
          );
        }
        return (
          <p key={i} className="whitespace-pre-wrap">
            {renderInline(b.text)}
          </p>
        );
      })}
    </div>
  );
}


type Block =
  | { type: "paragraph"; text: string }
  | { type: "list"; items: string[] }
  | { type: "heading"; text: string };


function parseBlocks(content: string): Block[] {
  // Split on blank lines, then within each block pull out bullet runs so a
  // lead-in sentence + bullet list (no blank line between them) still renders.
  const blocks: Block[] = [];
  const paragraphs = content.split(/\n{2,}/);
  for (const para of paragraphs) {
    const lines = para.split("\n");
    let buffer: string[] = [];
    let currentList: string[] = [];
    const flushBuffer = () => {
      if (buffer.length) {
        blocks.push({ type: "paragraph", text: buffer.join("\n") });
        buffer = [];
      }
    };
    const flushList = () => {
      if (currentList.length) {
        blocks.push({ type: "list", items: currentList });
        currentList = [];
      }
    };
    for (const line of lines) {
      const bullet = line.match(/^\s*[-*]\s+(.*)$/);
      const heading = line.match(/^#{1,6}\s+(.*)$/);
      if (bullet) {
        flushBuffer();
        currentList.push(bullet[1]);
      } else if (heading) {
        flushBuffer();
        flushList();
        blocks.push({ type: "heading", text: heading[1] });
      } else {
        flushList();
        buffer.push(line);
      }
    }
    flushList();
    flushBuffer();
  }
  return blocks;
}


function renderInline(text: string): ReactNode[] {
  // Order matters: [text](url) before raw URLs so we don't double-match the
  // URL inside a markdown link.
  const tokens: ReactNode[] = [];
  const regex =
    /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|https?:\/\/[^\s)]+|\*[^*\n]+\*)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      tokens.push(text.slice(lastIndex, match.index));
    }
    const raw = match[0];
    if (raw.startsWith("**")) {
      tokens.push(<strong key={`b-${key++}`}>{raw.slice(2, -2)}</strong>);
    } else if (raw.startsWith("`")) {
      tokens.push(
        <code
          key={`c-${key++}`}
          className="rounded bg-stone-100 text-stone-800"
          style={{ fontSize: 13.5, padding: "1px 5px" }}
        >
          {raw.slice(1, -1)}
        </code>,
      );
    } else if (raw.startsWith("[")) {
      // [label](url) — the url is model output (and the model reads emails
      // and Drive files), so only web/mail/tel links become anchors; a
      // javascript: or data: target renders as plain label text.
      const inner = raw.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      const href = inner ? safeHref(inner[2]) : undefined;
      if (inner && href) {
        tokens.push(
          <a
            key={`ml-${key++}`}
            href={href}
            target={isExternalHref(href) ? "_blank" : undefined}
            rel="noreferrer"
            className="text-violet-600 underline decoration-violet-300 underline-offset-2 hover:decoration-violet-500"
          >
            {inner[1]}
          </a>,
        );
      } else if (inner) {
        tokens.push(inner[1]);
      } else {
        tokens.push(raw);
      }
    } else if (raw.startsWith("http")) {
      // Strip trailing punctuation not meant to be part of the URL.
      const clean = raw.replace(/[),.;:]+$/, "");
      tokens.push(
        <a
          key={`a-${key++}`}
          href={safeHref(clean)}
          target="_blank"
          rel="noreferrer"
          className="break-all text-violet-600 underline-offset-2 hover:underline"
        >
          {clean}
        </a>,
      );
      if (clean.length < raw.length) {
        tokens.push(raw.slice(clean.length));
      }
    } else if (raw.startsWith("*")) {
      tokens.push(<em key={`i-${key++}`}>{raw.slice(1, -1)}</em>);
    }
    lastIndex = match.index + raw.length;
  }
  if (lastIndex < text.length) {
    tokens.push(text.slice(lastIndex));
  }
  return tokens;
}


// "03:17 PM" — local-time clock format, matches the Beacon widget.
function formatClock(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  });
}
