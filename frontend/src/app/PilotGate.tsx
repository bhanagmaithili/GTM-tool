import type { ReactNode } from "react";
import { Navigate, useParams, type Params } from "react-router-dom";

import { useMe } from "@/shared/session/me";
import { Spinner } from "@/shared/ui";

interface Props {
  flag: string;
  /** Where users without the flag go instead: the classic page for the same record. */
  fallback: (params: Readonly<Params>) => string;
  children: ReactNode;
}

/** Opens a rebuilt page only for users its pilot flag is on for. Fails safe to the classic page. */
export function PilotGate({ flag, fallback, children }: Props) {
  const params = useParams();
  const me = useMe();
  if (me.isLoading) {
    return (
      <div className="flex justify-center p-10">
        <Spinner />
      </div>
    );
  }
  if (!me.data?.flags.includes(flag)) return <Navigate to={fallback(params)} replace />;
  return <>{children}</>;
}
