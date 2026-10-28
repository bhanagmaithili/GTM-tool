import { Navigate } from "react-router-dom";
import { useAuth } from "../../lib/AuthContext";
import type { ReactNode } from "react";
import { BootScreen } from "@/app/BootScreen";

export default function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();

  if (loading) {
    return <BootScreen />;
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
}
