import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../lib/AuthContext";
import { LoginExchangeError, exchangeLoginCode, readLoginCode } from "../lib/authSession";

/**
 * Landing page of the Google sign-in redirect: /auth/callback#code=…
 *
 * The backend no longer puts the JWT in the URL (it ended up in history and
 * proxy logs). It sends a one-time code in the fragment — never sent to any
 * server — which this page swaps for the token, then waits for /me before
 * navigating, instead of guessing with a fixed delay.
 */
export default function AuthCallback() {
  const navigate = useNavigate();
  const { login } = useAuth();
  // Read on first render: the effect strips the fragment straight away and
  // React StrictMode runs effects twice in development.
  const [code] = useState(() => readLoginCode(window.location.hash));

  useEffect(() => {
    // Single-use and short-lived anyway, but don't leave it in the address bar.
    if (window.location.hash) {
      window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    }
    if (!code) {
      navigate("/login", { replace: true });
      return;
    }
    let cancelled = false;
    exchangeLoginCode(code)
      .then((token) => login(token))
      .then((user) => {
        if (cancelled) return;
        navigate(user ? "/pipeline" : "/login?error=session_check_failed", { replace: true });
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const reason = err instanceof LoginExchangeError ? err.reason : "signin_unavailable";
        navigate(`/login?error=${reason}`, { replace: true });
      });
    return () => {
      cancelled = true;
    };
  }, [code, login, navigate]);

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "#0a0e1a",
        color: "#8f98bd",
        fontSize: "15px",
      }}
    >
      Signing you in...
    </div>
  );
}
