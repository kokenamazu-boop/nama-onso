/**
 * Recovery rules for the Python sidecar's opened index.
 *
 * The Rust side restarts the sidecar on the next call after it exits, but a
 * fresh sidecar has no index open. Remember the last folder that was opened
 * and reopen it once before the next db.* call after an exit. Pure helpers
 * (no Tauri calls) so the decision stays testable under vitest.
 */

export type RecoveryState = {
  /** Folder last opened in the sidecar via db.open / db.build. */
  folder: string;
  /** Set when the sidecar exited; consumed by the next reopening attempt. */
  reopenPending: boolean;
};

export function createRecoveryState(): RecoveryState {
  return { folder: "", reopenPending: false };
}

/** Methods that rely on the index the sidecar currently has open. */
export function usesOpenIndex(method: string): boolean {
  if (method === "db.open") return false;
  return method.startsWith("db.") || method.startsWith("alchemy.");
}

/** The sidecar exited while it had an index open. */
export function noteSidecarExit(state: RecoveryState): void {
  if (state.folder) state.reopenPending = true;
}

/** db.open / db.build succeeded and left `folder` open in the sidecar. */
export function noteOpenedFolder(state: RecoveryState, folder: string): void {
  const value = folder.trim();
  if (!value) return;
  state.folder = value;
  state.reopenPending = false;
}

/**
 * Consume the pending reopen for `method` and return the folder to reopen.
 * Returns "" when the call needs no reopen. Pending is cleared here so one
 * sidecar exit leads to at most one reopening attempt (no retry loop).
 */
export function takeReopenFolder(state: RecoveryState, method: string): string {
  if (!usesOpenIndex(method) || !state.reopenPending) return "";
  state.reopenPending = false;
  return state.folder;
}
