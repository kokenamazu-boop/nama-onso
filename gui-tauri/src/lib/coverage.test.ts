import { describe, expect, it } from "vitest";
import { coverageCounts, coverageEntries, coverageTarget, type CoverageReport } from "./coverage";

function row(overrides: Partial<CoverageReport["rows"][string]> = {}) {
  return {
    count: 1,
    with_pitch: 1,
    pitch_min: 60,
    pitch_max: 60,
    pitch_spread: 0,
    len_min_ms: 120,
    len_max_ms: 120,
    ...overrides,
  };
}

function report(overrides: Partial<CoverageReport> = {}): CoverageReport {
  return {
    banks: 2,
    candidates: 4,
    distinct: 4,
    single: ["あ", "い", "う", "え"],
    rows: { あ: row(), い: row(), う: row(), え: row() },
    coverage: {},
    ...overrides,
  };
}

describe("coverageEntries", () => {
  it("keeps the Python row order and adds the mora name", () => {
    const data = report({
      rows: {
        い: row({ count: 1 }),
        あ: row({ count: 2 }),
      },
    });
    expect(coverageEntries(data).map((entry) => entry.name)).toEqual(["い", "あ"]);
    expect(coverageEntries(data)[1].count).toBe(2);
  });
});

describe("coverageCounts", () => {
  it("mirrors the CLI's two-plus / spread / both buckets", () => {
    const data = report({
      rows: {
        あ: row({ count: 2, pitch_spread: 0, len_min_ms: 100, len_max_ms: 100 }),
        い: row({ count: 3, pitch_spread: 3, len_min_ms: 100, len_max_ms: 110 }),
        う: row({ count: 1, pitch_spread: 5, len_min_ms: 100, len_max_ms: 160 }),
      },
    });
    expect(coverageCounts(data)).toEqual({ present: 3, two_plus: 2, spread: 2, both: 1 });
  });

  it("is empty for a folder with no banks", () => {
    expect(coverageCounts(report({ rows: {}, single: [], distinct: 0 }))).toEqual({
      present: 0,
      two_plus: 0,
      spread: 0,
      both: 0,
    });
  });
});

describe("coverageTarget", () => {
  it("returns null when no target text was given", () => {
    expect(coverageTarget(report())).toBeNull();
  });

  it("reads wanted / covered / missing when a target was given", () => {
    expect(
      coverageTarget(
        report({ coverage: { wanted: 5, covered: 4, missing: ["お"] } }),
      ),
    ).toEqual({ wanted: 5, covered: 4, missing: ["お"] });
  });

  it("still returns a target when nothing is missing", () => {
    expect(coverageTarget(report({ coverage: { wanted: 2, covered: 2, missing: [] } }))).toEqual({
      wanted: 2,
      covered: 2,
      missing: [],
    });
  });
});
