import { useEffect, useState } from "react";
import * as api from "../lib/api";
import {
  existingRecent,
  readRecent,
  RECENT_EVENT,
  type RecentRole,
} from "../lib/recent";

type RecentFoldersProps = {
  role: RecentRole;
  onPick: (path: string) => void;
  disabled?: boolean;
};

/**
 * A small history dropdown beside a folder field. It never replaces the input
 * or the 参照 button: picking an entry only fills the folder (through onPick),
 * and folders that no longer exist are left out at display time.
 */
export function RecentFolders({ role, onPick, disabled = false }: RecentFoldersProps) {
  const [items, setItems] = useState<string[]>([]);

  useEffect(() => {
    let disposed = false;

    const refresh = () => {
      const stored = readRecent(localStorage, role);
      if (!stored.length) {
        setItems([]);
        return;
      }
      void existingRecent(stored, api.pathExists).then((found) => {
        if (!disposed) setItems(found);
      });
    };

    refresh();
    const onRecent = (event: Event) => {
      const detail = (event as CustomEvent<{ role?: RecentRole }>).detail;
      if (detail?.role === role) refresh();
    };
    window.addEventListener(RECENT_EVENT, onRecent);
    return () => {
      disposed = true;
      window.removeEventListener(RECENT_EVENT, onRecent);
    };
  }, [role]);

  if (!items.length) return null;

  return (
    <select
      className="recent-select"
      value=""
      disabled={disabled}
      aria-label="最近使ったフォルダ"
      title="最近使ったフォルダ"
      onChange={(event) => {
        const path = event.target.value;
        if (path) onPick(path);
      }}
    >
      <option value="">履歴</option>
      {items.map((path) => (
        <option key={path} value={path}>
          {path}
        </option>
      ))}
    </select>
  );
}
