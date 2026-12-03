/**
 * Per-role recent folder history. Stored in localStorage next to the theme so
 * the window keeps its habits between runs. Pure helpers (no React) so the
 * add / promote / limit rules stay testable under vitest.
 */

export const RECENT_LIMIT = 8;
export const RECENT_EVENT = "nama:recent";

const KEY_PREFIX = "nama.onso.recent.";

export type RecentRole = "db" | "batch" | "curate.root" | "curate.out";

type StorageLike = {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
};

export function recentKey(role: RecentRole): string {
  return `${KEY_PREFIX}${role}`;
}

/** Windows treats both separators alike and ignores a trailing one. */
export function normalizePath(path: string): string {
  return path.trim().replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
}

/** Newest first, duplicates promoted to the front, capped at `limit`. */
export function pushRecent(
  list: readonly string[],
  path: string,
  limit = RECENT_LIMIT,
): string[] {
  const value = path.trim();
  if (!value) return [...list];
  const key = normalizePath(value);
  const rest = list.filter((item) => normalizePath(item) !== key);
  const cap = Math.max(1, limit);
  return [value, ...rest].slice(0, cap);
}

export function readRecent(storage: StorageLike, role: RecentRole): string[] {
  try {
    const raw = storage.getItem(recentKey(role));
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    // Replay from the oldest entry so the stored order survives the cleanup.
    return cleanRecent(parsed as unknown[]);
  } catch {
    return [];
  }
}

function cleanRecent(list: readonly unknown[]): string[] {
  let out: string[] = [];
  for (let index = list.length - 1; index >= 0; index -= 1) {
    const item = list[index];
    if (typeof item === "string") out = pushRecent(out, item);
  }
  return out;
}

export function writeRecent(
  storage: StorageLike,
  role: RecentRole,
  list: readonly string[],
): void {
  try {
    storage.setItem(
      recentKey(role),
      JSON.stringify(cleanRecent(list).slice(0, RECENT_LIMIT)),
    );
  } catch {
    // Storage can be full or disabled; history is a convenience only.
  }
}

export function recordRecent(
  storage: StorageLike,
  role: RecentRole,
  path: string,
): string[] {
  const next = pushRecent(readRecent(storage, role), path);
  writeRecent(storage, role, next);
  notifyRecent(role);
  return next;
}

function notifyRecent(role: RecentRole): void {
  if (typeof window === "undefined") return;
  try {
    window.dispatchEvent(new CustomEvent(RECENT_EVENT, { detail: { role } }));
  } catch {
    // Non-browser runtimes have no window; nothing to refresh.
  }
}

export type ExistsCheck = (path: string) => boolean | Promise<boolean>;

/** Drop entries whose folder is gone; a failing check counts as "gone". */
export async function existingRecent(
  list: readonly string[],
  exists: ExistsCheck,
): Promise<string[]> {
  const checks = await Promise.all(
    list.map(async (path) => {
      try {
        return await exists(path);
      } catch {
        return false;
      }
    }),
  );
  return list.filter((_, index) => checks[index]);
}
