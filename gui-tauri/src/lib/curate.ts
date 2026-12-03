import type { CurateRerecord, CurateSummary } from "./types";

/** Same labels and order as curate_gui.MODES (the value is what curate.py uses). */
export const CURATE_MODES = [
  { value: "two_take", label: "2テイク（_L/_H・推奨）" },
  { value: "single", label: "1テイク（単一音階）" },
  { value: "keep_usable", label: "使える分だけ残す" },
] as const;

export const CURATE_DEFAULT_SPLIT = "F#4";
export const CURATE_DEFAULT_NAME = "Nama Onso";

export function curateModeLabel(value: string): string {
  return CURATE_MODES.find((mode) => mode.value === value)?.label ?? CURATE_MODES[0].label;
}

/** curate.py raises this exact phrase before it analyses anything. */
export function needsOverwriteConfirm(message: string): boolean {
  return message.includes("出力先が空ではありません");
}

export function curateStatusLine(summary: CurateSummary): string {
  return `採用 ${summary.selected} / 再録候補 ${summary.rerecord}（エイリアス ${summary.aliases}）`;
}

export function curateSummaryLine(summary: CurateSummary): string {
  return (
    `テイク ${summary.takes} / エイリアス ${summary.aliases} / ` +
    `採用 ${summary.selected} / 除外 ${summary.rejected} / 再録候補 ${summary.rerecord}`
  );
}

/** C-5: features.csv is written by curate.run, so the log names it too. */
export function curateWriteListLine(): string {
  return (
    "書き出し: wav/ oto.ini character.yaml prefix.map " +
    "selection.csv rejected.csv rerecord.csv features.csv manifest.json"
  );
}

/** C-4: log every 500 takes, status (and progress text) every 200. */
export function curateLogStep(done: number): boolean {
  return done > 0 && done % 500 === 0;
}

export function curateStatusStep(done: number, total: number): boolean {
  return done === total || (done > 0 && done % 200 === 0);
}

export function curateProgressLine(done: number, total: number): string {
  return `解析中… ${done}/${total}`;
}

export function curateReportLines(rerecords: CurateRerecord[]): string[] {
  const lines: string[] = [];
  for (const row of rerecords.slice(0, 12)) {
    lines.push(`  ${row.priority} ${row.alias}: ${row.reason}`);
  }
  return lines;
}
