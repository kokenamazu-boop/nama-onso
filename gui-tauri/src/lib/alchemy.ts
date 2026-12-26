import { brightLabel, formatMs, pitchLabel } from "./format";
import type { RowRef } from "./types";

/** Crossfade bounds accepted by sidecar/alchemy.py. */
export const ALCHEMY_MIN_CROSSFADE_MS = 5;
export const ALCHEMY_MAX_CROSSFADE_MS = 60;
export const ALCHEMY_DEFAULT_CROSSFADE_MS = 20;

/** Material folder opened in the DB tab (shared with CurateTab). */
export const DB_FOLDER_KEY = "nama.onso.dbpilot.folder";

export type AlchemyCandidate = {
  bank_path: string;
  unit_id: string;
  name: string;
  display: string;
  phonemes: string;
  cons: string;
  vowel: string;
  midi: number | null;
  note: string;
  hz: number | null;
  bright: number | null;
  ms: number;
  start: number;
  end: number;
  favorite: boolean;
  tags: string;
  song: string;
};

export type AlchemyCandidatesResult = {
  kana: string;
  cons: string;
  vowel: string;
  phonemes: string[];
  cons_candidates: AlchemyCandidate[];
  vowel_candidates: AlchemyCandidate[];
  cons_empty: boolean;
  message: string;
};

export type AlchemyJoin = {
  mode: string;
  cons_kind: string;
  same_vowel: boolean;
  crossfade_ms: number;
  requested_crossfade_ms: number;
  scale: number;
  cut_delta_ms: number;
  spectral_diff: number | null;
  period_aligned: boolean;
  linear_crossfade: boolean;
  gain: number;
  normalization: number;
};

export type AlchemyRowRecord = {
  bank_path: string;
  unit_id: string;
  name: string;
  display: string;
  phonemes: string;
  cons: string;
  vowel: string;
  start: number | null;
  end: number | null;
  source: string;
};

export type AlchemyPreviewResult = {
  kana: string;
  phonemes: string[];
  cons: string;
  vowel: string;
  duration: number;
  vowel_start: number;
  join: AlchemyJoin;
  consonant: AlchemyRowRecord;
  vowel_candidate: AlchemyRowRecord;
  path: string;
};

export type AlchemySaveResult = AlchemyPreviewResult & {
  wav_path: string;
  bank_path: string;
  folder: string;
  unit_id: string;
  name: string;
  song: string;
  tags: string;
  mode: string;
};

export function candidateKey(candidate: Pick<AlchemyCandidate, "bank_path" | "unit_id">): string {
  return `${candidate.bank_path}|${candidate.unit_id}`;
}

export function candidateRef(
  candidate: Pick<AlchemyCandidate, "bank_path" | "unit_id">,
): RowRef {
  return { bank_path: candidate.bank_path, unit_id: candidate.unit_id };
}

/** Keep the slider / sidecar argument inside the accepted 5-60ms range. */
export function clampCrossfade(value: number): number {
  if (!Number.isFinite(value)) return ALCHEMY_DEFAULT_CROSSFADE_MS;
  const rounded = Math.round(value);
  return Math.min(ALCHEMY_MAX_CROSSFADE_MS, Math.max(ALCHEMY_MIN_CROSSFADE_MS, rounded));
}

export type CandidateCells = {
  label: string;
  pitch: string;
  bright: string;
  length: string;
  star: string;
};

/** The five columns shown on each candidate row. */
export function candidateCells(candidate: AlchemyCandidate): CandidateCells {
  return {
    label: candidate.display || candidate.name || "-",
    pitch: pitchLabel(candidate),
    bright: brightLabel(candidate),
    length: formatMs(candidate.ms),
    star: candidate.favorite ? "★" : "",
  };
}

/** First candidate on each side (the engine already sorted them). */
export function defaultSelection(result: AlchemyCandidatesResult): {
  consKey: string | null;
  vowelKey: string | null;
} {
  const cons = result.cons_candidates[0];
  const vowel = result.vowel_candidates[0];
  return {
    consKey: cons ? candidateKey(cons) : null,
    vowelKey: vowel ? candidateKey(vowel) : null,
  };
}

/** Reason shown on screen when one side has no candidate. */
export function emptySideMessage(
  result: Pick<
    AlchemyCandidatesResult,
    "cons" | "vowel" | "cons_empty" | "vowel_candidates" | "message"
  >,
): string {
  if (result.cons_empty) {
    return result.message || `子音「${result.cons}」の候補が素材にありません。`;
  }
  if (!result.vowel_candidates.length) {
    return `母音「${result.vowel}」の候補が素材にありません。`;
  }
  return "";
}

/** One-line description of the join returned by alchemy.preview / alchemy.save. */
export function joinSummary(join: AlchemyJoin): string {
  const parts = [`クロスフェード ${join.crossfade_ms.toFixed(1)}ms`];
  if (join.same_vowel) parts.push("同じ母音からつなぐ");
  if (join.period_aligned) parts.push("周期そろえ");
  if (join.mode === "simple") parts.push("単純クロスフェード");
  return parts.join(" ・ ");
}

export const ALCHEMY_NO_INDEX_MESSAGE =
  "索引が開かれていません。音素DBタブで素材フォルダを開いてから使えます。";
