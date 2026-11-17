import { Navigate, useLocation } from "react-router-dom";

import { tasksRedirectTarget } from "./tabs";

/** The standalone Marketing Tasks page is gone: its links land on the Marketing My day tabs. */
export function MarketingTasksRedirect() {
  const { search } = useLocation();
  return <Navigate to={tasksRedirectTarget(search)} replace />;
}

export default MarketingTasksRedirect;
