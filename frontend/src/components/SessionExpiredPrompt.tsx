/**
 * Inline "session expired" prompt, mounted by AuthProvider.
 *
 * Replaces the old hard redirect to /login on any 401, which threw away
 * whatever the rep had typed. Sign-in opens in a new tab; when the new token
 * lands in localStorage, AuthProvider (storage event) re-checks the session in
 * this tab and switches the prompt to "signed in again", so the rep can simply
 * retry what they were doing.
 */
interface SessionExpiredPromptProps {
  /** "expired" while signed out; "resumed" briefly after signing in again. */
  status: "expired" | "resumed";
  loginUrl: string;
  onDismiss: () => void;
}

export default function SessionExpiredPrompt({ status, loginUrl, onDismiss }: SessionExpiredPromptProps) {
  const expired = status === "expired";
  return (
    <div
      role={expired ? "alert" : "status"}
      aria-live={expired ? "assertive" : "polite"}
      style={{
        position: "fixed",
        top: 16,
        left: "50%",
        transform: "translateX(-50%)",
        // Above drawers, modals and the mobile bottom nav.
        zIndex: 2000,
        width: "min(560px, calc(100vw - 32px))",
        display: "flex",
        alignItems: "flex-start",
        gap: 12,
        padding: "12px 14px",
        borderRadius: 14,
        background: "#ffffff",
        border: `1px solid ${expired ? "#f5cfcd" : "#cfe8b8"}`,
        boxShadow: "0 18px 46px rgba(14, 38, 66, 0.18)",
        color: "#0f2744",
        fontSize: 13,
        lineHeight: 1.5,
      }}
    >
      <div style={{ flex: 1, minWidth: 0 }}>
        {expired ? (
          <>
            <div style={{ fontWeight: 800, marginBottom: 2 }}>Session expired — sign in again</div>
            <div style={{ color: "#5b6f86" }}>
              Sign in in a new tab. This page and anything you've typed stay here; once you're back, retry
              your last action.
            </div>
            <a
              href={loginUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="crm-button primary"
              style={{ display: "inline-flex", alignItems: "center", marginTop: 10, minHeight: 34, padding: "0 14px", textDecoration: "none" }}
            >
              Sign in again
            </a>
          </>
        ) : (
          <div style={{ fontWeight: 700 }}>You're signed in again — retry your last action.</div>
        )}
      </div>
      <button
        type="button"
        onClick={onDismiss}
        aria-label={expired ? "Dismiss session expired message" : "Dismiss"}
        className="crm-button soft"
        style={{ minHeight: 30, padding: "0 9px", flexShrink: 0 }}
      >
        ×
      </button>
    </div>
  );
}
