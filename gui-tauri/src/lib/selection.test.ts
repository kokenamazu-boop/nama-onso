import { describe, expect, it } from "vitest";
import { clickSelection, selectedRows } from "./selection";
import { rowKey } from "./format";
import type { Row } from "./types";

function row(bank: string, id: string): Row {
  return { bank_path: bank, unit_id: id } as Row;
}

const rows = [row("a.json", "1"), row("a.json", "2"), row("a.json", "3"), row("a.json", "4")];
const keys = rows.map(rowKey);
const plain = { shiftKey: false, toggleKey: false };
const ctrl = { shiftKey: false, toggleKey: true };
const shift = { shiftKey: true, toggleKey: false };
const ctrlShift = { shiftKey: true, toggleKey: true };

describe("clickSelection", () => {
  it("selects one row on a plain click", () => {
    const result = clickSelection(keys, new Set(keys.slice(0, 2)), 0, 2, plain);
    expect([...result.selected]).toEqual([keys[2]]);
    expect(result.activeKey).toBe(keys[2]);
    expect(result.anchorIndex).toBe(2);
  });

  it("adds and removes rows on Ctrl+click", () => {
    const added = clickSelection(keys, new Set([keys[0]]), 0, 2, ctrl);
    expect([...added.selected].sort()).toEqual([keys[0], keys[2]].sort());
    expect(added.anchorIndex).toBe(2);

    const removed = clickSelection(keys, new Set([keys[0], keys[2]]), 2, 0, ctrl);
    expect([...removed.selected]).toEqual([keys[2]]);
    expect(removed.activeKey).toBe(keys[0]);
  });

  it("selects a range from the anchor on Shift+click", () => {
    const down = clickSelection(keys, new Set([keys[0]]), 0, 2, shift);
    expect([...down.selected]).toEqual(keys.slice(0, 3));
    expect(down.anchorIndex).toBe(0);

    const up = clickSelection(keys, new Set([keys[1]]), 1, 3, shift);
    expect([...up.selected]).toEqual(keys.slice(1, 4));
  });

  it("extends the existing selection on Ctrl+Shift+click", () => {
    const result = clickSelection(keys, new Set([keys[3]]), 1, 2, ctrlShift);
    expect(result.selected.has(keys[3])).toBe(true);
    expect(result.selected.has(keys[1])).toBe(true);
    expect(result.selected.has(keys[2])).toBe(true);
  });

  it("treats Shift+click without an anchor as a plain click", () => {
    const result = clickSelection(keys, new Set(), null, 1, shift);
    expect([...result.selected]).toEqual([keys[1]]);
  });

  it("keeps only rows that still exist after a refresh", () => {
    const next = selectedRows(rows.slice(0, 2), new Set([keys[0], keys[3]]));
    expect(next.map(rowKey)).toEqual([keys[0]]);
  });
});
