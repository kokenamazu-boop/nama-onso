/**
 * Stage 3 coverage view (mirrors `coverage.py`).
 *
 * The sidecar's `coverage.report` returns `coverage.report(folder, target)`
 * unchanged, so these helpers only read that shape; all judging stays in
 * `coverage.py` (`collect` / `summarise` / `target_morae`).
 */

export type CoverageRowStats = {
  count: number;
  with_pitch: number;
  pitch_min: number | null;
  pitch_max: number | null;
  pitch_spread: number;
  len_min_ms: number;
  len_max_ms: number;
};

export type CoverageTarget = {
  wanted: number;
  covered: number;
  missing: string[];
};

export type CoverageReport = {
  banks: number;
  candidates: number;
  distinct: number;
  single: string[];
  /** Python emits `dict(sorted(rows.items()))`, so key order is already name order. */
  rows: Record<string, CoverageRowStats>;
  /** `{}` when no target text was given, otherwise `{wanted, covered, missing}`. */
  coverage: CoverageTarget | Record<string, never>;
};

export type CoverageEntry = CoverageRowStats & { name: string };

export type CoverageCounts = {
  /** Distinct morae that have at least one candidate (= report.distinct). */
  present: number;
  /** Morae with two or more candidates (`r["count"] >= 2`). */
  two_plus: number;
  /** `pitch_spread >= 2` semitones. */
  spread: number;
  /** `pitch_spread >= 2` and length range >= 40 ms, the CLI's "both" count. */
  both: number;
};

/** Stable order from the Python report; no JS locale re-sorting. */
export function coverageEntries(report: CoverageReport): CoverageEntry[] {
  return Object.entries(report.rows).map(([name, stats]) => ({ name, ...stats }));
}

/** Same three buckets `coverage.print_report` prints above the table. */
export function coverageCounts(report: CoverageReport): CoverageCounts {
  const rows = Object.values(report.rows);
  return {
    present: rows.length,
    two_plus: rows.filter((row) => row.count >= 2).length,
    spread: rows.filter((row) => row.pitch_spread >= 2).length,
    both: rows.filter(
      (row) => row.pitch_spread >= 2 && row.len_max_ms - row.len_min_ms >= 40,
    ).length,
  };
}

/** True when the user gave target text, i.e. `coverage` is the populated object. */
export function coverageTarget(report: CoverageReport): CoverageTarget | null {
  const coverage = report.coverage as Partial<CoverageTarget>;
  if (typeof coverage.wanted !== "number") return null;
  return {
    wanted: coverage.wanted,
    covered: typeof coverage.covered === "number" ? coverage.covered : 0,
    missing: Array.isArray(coverage.missing) ? coverage.missing : [],
  };
}
