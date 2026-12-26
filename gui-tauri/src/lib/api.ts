import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import {
  createRecoveryState,
  noteOpenedFolder,
  noteSidecarExit,
  takeReopenFolder,
  usesOpenIndex,
} from "./sidecarRecovery";
import type { OpenResult, PilotPaths, SidecarStatus } from "./types";

const recovery = createRecoveryState();
let reopenInFlight: Promise<void> | null = null;

function folderFromCall(method: string, params: object, result: unknown): string {
  if (result && typeof result === "object") {
    const folder = (result as { folder?: unknown }).folder;
    if (typeof folder === "string" && folder.trim()) return folder;
  }
  if (method === "db.open") {
    const folder = (params as { folder?: unknown }).folder;
    if (typeof folder === "string") return folder;
  }
  if (method === "db.build") {
    const folders = (params as { folders?: unknown }).folders;
    if (Array.isArray(folders) && typeof folders[0] === "string") return folders[0];
  }
  return "";
}

function rememberFolder(method: string, params: object, result: unknown): void {
  if (method !== "db.open" && method !== "db.build") return;
  const folder = folderFromCall(method, params, result);
  if (folder) noteOpenedFolder(recovery, folder);
}

/**
 * Reopen the last folder on a freshly restarted sidecar before the first
 * db.* call that needs the open index. The failed call itself is never
 * retried automatically (a write must not run twice).
 */
async function reopenIndexIfNeeded(method: string): Promise<void> {
  if (!usesOpenIndex(method)) return;
  if (reopenInFlight) {
    await reopenInFlight;
    return;
  }
  const folder = takeReopenFolder(recovery, method);
  if (!folder) return;
  const task = (async () => {
    const result = await invoke<OpenResult>("sidecar_call", {
      method: "db.open",
      params: { folder },
    });
    rememberFolder("db.open", { folder }, result);
  })();
  reopenInFlight = task;
  try {
    await task;
  } finally {
    if (reopenInFlight === task) reopenInFlight = null;
  }
}

/** One JSON Lines request through the Rust sidecar bridge. */
export async function call<T>(method: string, params: object = {}): Promise<T> {
  await reopenIndexIfNeeded(method);
  const result = await invoke<T>("sidecar_call", { method, params });
  rememberFolder(method, params, result);
  return result;
}

/** Watch sidecar exits so the next db.* call can reopen the last index. */
export function watchSidecarStatus(): Promise<UnlistenFn> {
  return listen<SidecarStatus>("sidecar://status", (event) => {
    if (event.payload?.running === false) noteSidecarExit(recovery);
  });
}

export type ProgressData = {
  phase?: string;
  folder?: string;
  index?: number;
  total?: number;
  done?: boolean | number;
  stage?: string;
  file?: string;
  name?: string;
  status?: string;
};

export function onProgress(handler: (data: ProgressData) => void): Promise<UnlistenFn> {
  return listen<{ event: string; data: ProgressData }>("sidecar://event", (event) => {
    if (event.payload?.event === "progress") {
      handler(event.payload.data ?? {});
    }
  });
}

export function onSidecarStatus(handler: (status: SidecarStatus) => void): Promise<UnlistenFn> {
  return listen<SidecarStatus>("sidecar://status", (event) => {
    handler(event.payload);
  });
}

export function getSidecarStatus(): Promise<{ running: boolean; python: string }> {
  return invoke("sidecar_status");
}

export function getPilotPaths(): Promise<PilotPaths> {
  return invoke("pilot_paths");
}

export async function readFileBytes(path: string): Promise<ArrayBuffer> {
  const data = await invoke<ArrayBuffer | Uint8Array>("read_file_bytes", { path });
  if (data instanceof ArrayBuffer) return data;
  // Defensive: older IPC paths hand back a Uint8Array view.
  return data.slice().buffer as ArrayBuffer;
}

/** True when `path` is an existing folder (recent-folder candidates). */
export function pathExists(path: string): Promise<boolean> {
  return invoke("path_exists", { path });
}

export function revealInExplorer(path: string): Promise<void> {
  return invoke("reveal_in_explorer", { path });
}

/** Open a folder or file with the OS default handler. */
export function openPath(path: string): Promise<void> {
  return invoke("open_path", { path });
}

/** Allow the opened WAV through Tauri's asset protocol (streaming playback). */
export function allowMediaPath(path: string): Promise<void> {
  return invoke("allow_media_path", { path });
}

export function getStartupWav(): Promise<string | null> {
  return invoke("startup_wav");
}
