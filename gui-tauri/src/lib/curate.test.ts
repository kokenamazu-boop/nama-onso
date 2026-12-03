import { describe, expect, it } from "vitest";
import {
  CURATE_MODES,
  curateLogStep,
  curateModeLabel,
  curateReportLines,
  curateStatusLine,
  curateStatusStep,
  curateSummaryLine,
  curateWriteListLine,
  needsOverwriteConfirm,
} from "./curate";
import type { CurateRerecord, CurateSummary } from "./types";

const summary: CurateSummary = {
  takes: 20,
  aliases: 8,
  selected: 12,
  rejected: 3,
  rerecord: 2,
  wavs_written: 9,
};

describe("curate modes", () => {
  it("keeps the tkinter labels and order", () => {
    expect(CURATE_MODES.map((mode) => mode.label)).toEqual([
      "2テイク（_L/_H・推奨）",
      "1テイク（単一音階）",
      "使える分だけ残す",
    ]);
    expect(CURATE_MODES.map((mode) => mode.value)).toEqual(["two_take", "single", "keep_usable"]);
  });

  it("falls back to the first label for an unknown mode", () => {
    expect(curateModeLabel("two_take")).toBe("2テイク（_L/_H・推奨）");
    expect(curateModeLabel("nope")).toBe("2テイク（_L/_H・推奨）");
  });
});

describe("curate result lines", () => {
  it("matches CuratorWindow.report status and summary", () => {
    expect(curateStatusLine(summary)).toBe("採用 12 / 再録候補 2（エイリアス 8）");
    expect(curateSummaryLine(summary)).toBe(
      "テイク 20 / エイリアス 8 / 採用 12 / 除外 3 / 再録候補 2",
    );
  });

  it("names features.csv (C-5)", () => {
    expect(curateWriteListLine()).toContain("features.csv");
    expect(curateWriteListLine()).toContain("manifest.json");
  });

  it("shows the first 12 rerecords with priority and reason", () => {
    const rows: CurateRerecord[] = Array.from({ length: 14 }, (_, index) => ({
      alias: `あ${index}`,
      priority: "P1",
      kind: "other",
      best_wav: `w${index}.wav`,
      jump_db: null,
      prevoicing_ms: null,
      voice_bar_ms: null,
      vowel_ms: null,
      reason: `理由${index}`,
      target: "vowel>=100ms",
    }));
    const lines = curateReportLines(rows);
    expect(lines).toHaveLength(12);
    expect(lines[0]).toBe("  P1 あ0: 理由0");
    expect(lines[11]).toBe("  P1 あ11: 理由11");
  });
});

describe("curate progress thinning (C-4)", () => {
  it("logs every 500 takes and updates status every 200 or at the end", () => {
    expect(curateLogStep(499)).toBe(false);
    expect(curateLogStep(500)).toBe(true);
    expect(curateLogStep(0)).toBe(false);
    expect(curateStatusStep(200, 1000)).toBe(true);
    expect(curateStatusStep(250, 1000)).toBe(false);
    expect(curateStatusStep(1000, 1000)).toBe(true);
  });
});

describe("needsOverwriteConfirm", () => {
  it("recognises the non-empty output error from curate.run", () => {
    expect(
      needsOverwriteConfirm("出力先が空ではありません（--force で上書き）: D:\\out"),
    ).toBe(true);
    expect(needsOverwriteConfirm("WAVがありません: D:\\takes")).toBe(false);
  });
});
