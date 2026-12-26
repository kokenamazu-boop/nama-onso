import type { Row } from "./types";

export const SORT_CHOICES = [
  { label: "発音", key: "name" },
  { label: "音程", key: "midi" },
  { label: "明るさ", key: "bright" },
  { label: "長さ", key: "length" },
  { label: "素材集", key: "bank" },
  { label: "子音", key: "cons" },
  { label: "母音", key: "vowel" },
  { label: "前の母音", key: "prev_vowel" },
  { label: "次の子音", key: "next_cons" },
  { label: "確認済み", key: "checked" },
  { label: "★", key: "favorite" },
  { label: "曲名", key: "song" },
] as const;

export function rowKey(row: Pick<Row, "bank_path" | "unit_id">): string {
  return `${row.bank_path}|${row.unit_id}`;
}

/**
 * db.search's `display` is derived from the phonemes again, which drops a
 * pitch-style alias such as "あA3" back to "あ". When an alias exists
 * (name !== raw_name) the table shows it exactly, as the spec requires.
 */
export function rowLabel(row: Pick<Row, "name" | "raw_name" | "display">): string {
  return row.name !== row.raw_name ? row.name : row.display;
}

export function sortLabel(key: string): string {
  return SORT_CHOICES.find((choice) => choice.key === key)?.label ?? key;
}

export function basename(path: string): string {
  const parts = path.split(/[\\/]/);
  return parts[parts.length - 1] || path;
}

export function joinPath(folder: string, name: string): string {
  const separator = folder.includes("\\") ? "\\" : "/";
  return `${folder.replace(/[\\/]+$/, "")}${separator}${name}`;
}

export function formatMs(ms: number): string {
  return Math.round(ms).toString();
}

/** 明るさ column text: rounded Hz, or "-" when it could not be measured. */
export function brightLabel(row: Pick<Row, "bright">): string {
  const value = row.bright;
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return "-";
  return Math.round(value).toString();
}

const NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const NOTE_RE = /^[A-G]#?-?\d+$/;
const NUMBER_RE = /^\d+(?:\.\d+)?$/;

function midiToNote(midi: number): string {
  const n = Math.round(midi);
  return NOTE_NAMES[((n % 12) + 12) % 12] + String(Math.floor(n / 12) - 1);
}

function formatHz(hz: number): string {
  return `${Math.round(hz)} Hz`;
}

/**
 * Pitch column text. Always a note name when one can be derived; a row without
 * a note shows the measured Hz in parentheses instead of a bare number, so the
 * column never mixes "D4" and "481". A numeric `note` is treated as Hz too —
 * an index built by another tool may have put a frequency in the wrong field.
 */
export function pitchLabel(row: Pick<Row, "note" | "midi" | "hz">): string {
  const note = (row.note ?? "").trim();
  if (NOTE_RE.test(note)) return note;
  const midi = typeof row.midi === "number" && Number.isFinite(row.midi) ? row.midi : null;
  if (midi !== null && midi >= 0 && midi <= 127) return midiToNote(midi);
  let hz = typeof row.hz === "number" && Number.isFinite(row.hz) && row.hz > 0 ? row.hz : null;
  if (hz === null && NUMBER_RE.test(note)) hz = Number(note);
  if (hz === null && midi !== null && midi > 0) hz = midi;
  return hz === null ? "—" : `— (${formatHz(hz)})`;
}

export function formatSeconds(seconds: number): string {
  return seconds.toFixed(3);
}

export function errorText(error: unknown): string {
  if (typeof error === "string") return error;
  if (error instanceof Error) return error.message;
  return String(error);
}
