import type { BatchRow } from "./types";

/**
 * Lyrics sources offered in the GUI. The separator stays on the CLI only
 * (B-2), so this list has no "separator" entry.
 */
export const LYRICS_MODES = [
  { value: "auto", label: "自動（.txt → 曲名_歌詞 → ファイル名）" },
  { value: "name", label: "曲名_歌詞の右側" },
  { value: "stem", label: "ファイル名そのまま" },
  { value: "txt", label: "サイドカーの .txt のみ" },
] as const;

export type BatchOutcome = "ok" | "failed" | "skipped";

export function batchOutcome(status: string): BatchOutcome {
  if (status === "OK") return "ok";
  if (status === "失敗") return "failed";
  return "skipped";
}

export type BatchSummary = {
  ok: number;
  failed: number;
  skipped: number;
  units: number;
};

/** Same three buckets the sidecar reports, recomputed from the rows. */
export function summarizeBatch(rows: readonly BatchRow[]): BatchSummary {
  const summary: BatchSummary = { ok: 0, failed: 0, skipped: 0, units: 0 };
  for (const row of rows) {
    summary[batchOutcome(row.status)] += 1;
    summary.units += row.units || 0;
  }
  return summary;
}

export type BatchProgressInfo = {
  index: number;
  total: number;
  file: string;
  status: string;
  stage: string;
};

/** "3/12 曲名_あいう.wav を処理中" / "3/12 曲名_あいう.wav OK". */
export function batchProgressText(info: BatchProgressInfo | null): string {
  if (!info || info.total <= 0) return "";
  const head = `${info.index}/${info.total}`;
  if (info.stage === "done") {
    return `${head} ${info.file}${info.status ? ` ${info.status}` : ""}`;
  }
  return `${head} ${info.file} を処理中…`;
}
