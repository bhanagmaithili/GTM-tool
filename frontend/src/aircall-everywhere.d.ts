declare module "aircall-everywhere" {
  interface AircallWorkspaceOptions {
    domToLoadWorkspace: string;
    onLogin?: (settings: { user?: { email?: string; first_name?: string; last_name?: string } }) => void;
    onLogout?: () => void;
    integrationToLoad?: string;
    size?: "big" | "small" | "auto";
    debug?: boolean;
  }

  export default class AircallWorkspace {
    constructor(options: AircallWorkspaceOptions);
    send(event: string, data?: Record<string, unknown>, callback?: (success: boolean, data?: unknown) => void): void;
    on(event: string, callback: (data?: Record<string, unknown>) => void): void;
    removeListener(event: string, callback: (data?: Record<string, unknown>) => void): void;
    isLoggedIn(callback: (loggedIn: boolean) => void): void;
  }
}
