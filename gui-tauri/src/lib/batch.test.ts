import { describe, expect, it } from "vitest";
import { batchOutcome, batchProgressText, summarizeBatch } from "./batch";
import type { BatchRow } from "./types";

function row(status: string, units = 0): BatchRow {
  return { file: `${status}.wav`, lyrics: "", units, pitch: 0, status, note: "" };
}

describe("batchOutcome", () => {
  it("maps OK and 失敗, and treats every skip note as skipped", () => {
    expect(batchOutcome("OK")).toBe("ok");
    expect(batchOutcome("失敗")).toBe("failed");
    expect(batchOutcome("既存のためスキップ")).toBe("skipped");
    expect(batchOutcome("既存(同じ音声)のためスキップ")).toBe("skipped");
    expect(batchOutcome("歌詞なし")).toBe("skipped");
    expect(batchOutcome("歌詞がかなでない")).toBe("skipped");
    expect(batchOutcome("予定")).toBe("skipped");
  });
});

describe("summarizeBatch", () => {
  it("counts the three outcomes and sums units", () => {
    expect(
      summarizeBatch([
        row("OK", 3),
        row("OK", 2),
        row("失敗", 0),
        row("既存のためスキップ", 0),
        row("歌詞なし", 0),
      ]),
    ).toEqual({ ok: 2, failed: 1, skipped: 2, units: 5 });
  });

  it("is empty for no rows", () => {
    expect(summarizeBatch([])).toEqual({ ok: 0, failed: 0, skipped: 0, units: 0 });
  });
});

describe("batchProgressText", () => {
  it("shows the current file while it is being processed", () => {
    expect(
      batchProgressText({ index: 3, total: 12, file: "曲名_あいう.wav", status: "", stage: "start" }),
    ).toBe("3/12 曲名_あいう.wav を処理中…");
  });

  it("shows the status after the file finished", () => {
    expect(
      batchProgressText({ index: 3, total: 12, file: "曲名_あいう.wav", status: "OK", stage: "done" }),
    ).toBe("3/12 曲名_あいう.wav OK");
  });

  it("is blank without a total", () => {
    expect(batchProgressText(null)).toBe("");
    expect(
      batchProgressText({ index: 1, total: 0, file: "a.wav", status: "", stage: "start" }),
    ).toBe("");
  });
});
