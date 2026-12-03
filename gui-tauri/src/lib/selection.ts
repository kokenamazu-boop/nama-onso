import { rowKey } from "./format";
import type { Row } from "./types";

export type ClickModifiers = {
  shiftKey: boolean;
  /** Ctrl on Windows/Linux, Cmd on macOS. */
  toggleKey: boolean;
};

export type ClickResult = {
  selected: Set<string>;
  activeKey: string;
  /** Range anchor. Kept on Shift+click so repeated ranges grow from the same row. */
  anchorIndex: number | null;
};

/**
 * OS-style table selection:
 * - plain click selects one row
 * - Ctrl/Cmd+click toggles a row
 * - Shift+click selects the range from the anchor (Ctrl+Shift adds to it)
 */
export function clickSelection(
  rowKeys: string[],
  current: Set<string>,
  anchorIndex: number | null,
  index: number,
  modifiers: ClickModifiers,
): ClickResult {
  const key = rowKeys[index];
  if (modifiers.shiftKey && anchorIndex !== null) {
    const start = Math.min(anchorIndex, index);
    const end = Math.max(anchorIndex, index);
    const next = new Set(modifiers.toggleKey ? current : []);
    for (let i = start; i <= end && i < rowKeys.length; i += 1) next.add(rowKeys[i]);
    return { selected: next, activeKey: key, anchorIndex };
  }
  if (modifiers.toggleKey) {
    const next = new Set(current);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    return { selected: next, activeKey: key, anchorIndex: index };
  }
  return { selected: new Set([key]), activeKey: key, anchorIndex: index };
}

/** Rows in table order that are currently selected. */
export function selectedRows(rows: Row[], selected: Set<string>): Row[] {
  return rows.filter((row) => selected.has(rowKey(row)));
}
