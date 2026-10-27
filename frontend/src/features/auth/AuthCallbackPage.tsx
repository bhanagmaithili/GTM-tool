import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "@/app/shell/legacy";
import { exchangeLoginCode, LoginExchangeError, readLoginCode } from "@/shared/session/signin";
import { Spinner } from "@/shared/ui";

/**
 * Where Google sends people back: /auth/callback#code=…
 *
 * The one-time code is swapped for the session token, then the account is checked before opening
 * the app, instead of guessing with a fixed delay. The code never stays in the address bar.
 */
export default function AuthCallbackPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  // Read on first render: the effect strips the fragment straight away, and StrictMode runs effects twice.
  const [code] = useState(() => readLoginCode(window.location.hash));

  useEffect(() => {
    if (window.location.hash) window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    if (!code) {
      navigate("/login", { replace: true });
      return;
    }
    let cancelled = false;
    exchangeLoginCode(code)
      .then((token) => login(token))
      .then((user) => {
        if (!cancelled) navigate(user ? "/" : "/login?error=session_check_failed", { replace: true });
      })
      .catch((error: unknown) => {
        if (!cancelled) navigate(`/login?error=${error instanceof LoginExchangeError ? error.reason : "signin_unavailable"}`, { replace: true });
      });
    return () => {
      cancelled = true;
    };
  }, [code, login, navigate]);

  return (
    <main data-ui="" className="grid min-h-dvh place-items-center bg-surface-raised font-ui text-sm text-fg-muted">
      <span className="flex items-center gap-2">
        <Spinner /> Signing you in…
      </span>
    </main>
  );
}
