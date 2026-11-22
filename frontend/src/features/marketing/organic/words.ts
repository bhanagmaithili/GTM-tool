/** The exact words of mock screen 6 ("What a person sees when something is refused, empty or waiting"). The words are final; they may not be changed without Reqs. Words that carry a number or a date are functions. */
export const NEVER_RAN = 'The monitor has not run yet. It runs on Monday at 06:00, or press "Run the monitor now".';
export const NO_COMPETITORS = "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking.";
export const NOT_TRACKED_YET = "Not tracked yet: the live address of this page is missing, so citations cannot be matched. Enter it in Publish.";
export const NOT_CITED_4_WEEKS = 'Not cited yet after 4 weeks. The page stays in "Answer pages we published" and is checked every week.';
export const NOT_ON_NEW_FLOW = "Not added: this channel is not on the new flow yet. Raghav approves the setup, then the CEO switches it on.";
export const NOT_ON_NEW_FLOW_FINDING = 'Not added: this channel is not on the new flow yet. Use "Fix it (make a task)" meanwhile.';
export const AUDITS_OFF = "Audit not run: audits are switched off. A marketing admin turns them on.";
export const NO_FIX_OWNER = "No task made: the channel has no fix owner. Set one under Audit in the channel setup.";
export const alreadyInPlan = (date: string) => `Already in Plan: slot ${date}.`;
export const noFindings = (pages: number, date: string) => `No findings: ${pages} pages checked on ${date}, nothing wrong.`;
export const hiddenBelow = (n: number, severity: string, threshold: string) => `${n} ${severity} finding${n === 1 ? " is" : "s are"} hidden by "Show findings at least: ${threshold}".`;
export const fixedOn = (date: string) => `Fixed on ${date}: please check.`;
export const NEEDS_INPUT_NOTE = "No paid run was made.";
