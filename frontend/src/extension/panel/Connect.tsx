import { ExternalLink } from "lucide-react";

import { Button } from "@/shared/ui";
import { CRM_URL } from "../config";

/** Signed out: nothing to set up, just the CRM. Being signed in there signs the extension in within seconds. */
export function Connect() {
  return (
    <div className="flex flex-col items-start gap-3 rounded-lg border border-line bg-surface p-4">
      <div>
        <h2 className="text-sm font-semibold text-fg">Open the CRM to start</h2>
        <p className="mt-1 text-sm text-fg-muted">
          There's nothing to sign in to here. Once you're signed in to the CRM in any tab, this panel signs itself in, and stays signed in while you
          use it.
        </p>
      </div>
      <Button variant="primary" onClick={() => void chrome.tabs.create({ url: CRM_URL })}>
        Open the CRM <ExternalLink />
      </Button>
      <ul className="list-disc pl-4 text-xs text-fg-muted">
        <li>On LinkedIn, see who owns a person or company and log your LinkedIn steps.</li>
        <li>On any company's website, see its account, or add it.</li>
        <li>Save job posts and news as buying signals.</li>
      </ul>
    </div>
  );
}
