import { describe, expect, it } from "vitest";
import {
  ALCHEMY_DEFAULT_CROSSFADE_MS,
  ALCHEMY_MAX_CROSSFADE_MS,
  ALCHEMY_MIN_CROSSFADE_MS,
  candidateCells,
  candidateKey,
  candidateRef,
  clampCrossfade,
  defaultSelection,
  emptySideMessage,
  joinSummary,
  type AlchemyCandidate,
  type AlchemyCandidatesResult,
  type AlchemyJoin,
} from "./alchemy";

function candidate(overrides: Partial<AlchemyCandidate> = {}): AlchemyCandidate {
  return {
    bank_path: "D:\\banks\\そら.nama-voices.json",
    unit_id: "u001",
    name: "k a",
    display: "か",
    phonemes: "k a",
    cons: "k",
    vowel: "a",
    midi: 62,
    note: "D4",
    hz: 293.66,
    bright: 1420.4,
    ms: 320.6,
    start: 0.1,
    end: 0.42,
    favorite: false,
    tags: "",
    song: "そら",
    ...overrides,
  };
}

function result(overrides: Partial<AlchemyCandidatesResult> = {}): AlchemyCandidatesResult {
  return {
    kana: "か",
    cons: "k",
    vowel: "a",
    phonemes: ["k", "a"],
    cons_candidates: [candidate()],
    vowel_candidates: [candidate({ unit_id: "u002", name: "a", display: "あ", cons: "" })],
    cons_empty: false,
    message: "",
    ...overrides,
  };
}

function join(overrides: Partial<AlchemyJoin> = {}): AlchemyJoin {
  return {
    mode: "alchemy",
    cons_kind: "plosive",
    same_vowel: false,
    crossfade_ms: 10,
    requested_crossfade_ms: 20,
    scale: 0.5,
    cut_delta_ms: 0,
    spectral_diff: 0.4,
    period_aligned: false,
    linear_crossfade: false,
    gain: 1,
    normalization: 1,
    ...overrides,
  };
}

describe("alchemy candidate rows", () => {
  it("shows pronunciation, pitch, brightness, length and star", () => {
    expect(candidateCells(candidate())).toEqual({
      label: "か",
      pitch: "D4",
      bright: "1420",
      length: "321",
      star: "",
    });
    expect(
      candidateCells(
        candidate({ favorite: true, bright: null, midi: null, hz: null, note: "-" }),
      ),
    ).toEqual({
      label: "か",
      pitch: "—",
      bright: "-",
      length: "321",
      star: "★",
    });
  });

  it("falls back to the raw name when display is empty", () => {
    expect(candidateCells(candidate({ display: "", name: "k a" })).label).toBe("k a");
  });

  it("builds the reference sent to alchemy.preview / alchemy.save", () => {
    const row = candidate();
    expect(candidateKey(row)).toBe("D:\\banks\\そら.nama-voices.json|u001");
    expect(candidateRef(row)).toEqual({
      bank_path: "D:\\banks\\そら.nama-voices.json",
      unit_id: "u001",
    });
  });
});

describe("crossfade slider", () => {
  it("keeps the value inside 5-60ms", () => {
    expect(clampCrossfade(1)).toBe(ALCHEMY_MIN_CROSSFADE_MS);
    expect(clampCrossfade(250)).toBe(ALCHEMY_MAX_CROSSFADE_MS);
    expect(clampCrossfade(20.6)).toBe(21);
  });

  it("uses the default for non-numeric values", () => {
    expect(clampCrossfade(Number.NaN)).toBe(ALCHEMY_DEFAULT_CROSSFADE_MS);
    expect(clampCrossfade(Number.POSITIVE_INFINITY)).toBe(ALCHEMY_DEFAULT_CROSSFADE_MS);
  });
});

describe("alchemy candidate state", () => {
  it("selects the first sorted candidate on both sides", () => {
    expect(defaultSelection(result())).toEqual({
      consKey: "D:\\banks\\そら.nama-voices.json|u001",
      vowelKey: "D:\\banks\\そら.nama-voices.json|u002",
    });
  });

  it("selects nothing when a side is empty", () => {
    expect(
      defaultSelection(result({ cons_candidates: [], cons_empty: true, message: "子音なし" })),
    ).toEqual({ consKey: null, vowelKey: "D:\\banks\\そら.nama-voices.json|u002" });
  });

  it("explains a missing consonant or vowel", () => {
    expect(
      emptySideMessage(result({ cons_candidates: [], cons_empty: true, message: "子音「k」の候補が素材にありません。" })),
    ).toBe("子音「k」の候補が素材にありません。");
    expect(
      emptySideMessage(result({ cons_empty: true, message: "" })),
    ).toBe("子音「k」の候補が素材にありません。");
    expect(
      emptySideMessage(result({ vowel_candidates: [] })),
    ).toBe("母音「a」の候補が素材にありません。");
    expect(emptySideMessage(result())).toBe("");
  });
});

describe("alchemy join summary", () => {
  it("names the effective crossfade and stage A helpers", () => {
    expect(joinSummary(join())).toBe("クロスフェード 10.0ms");
    expect(joinSummary(join({ same_vowel: true, period_aligned: true, crossfade_ms: 28 }))).toBe(
      "クロスフェード 28.0ms ・ 同じ母音からつなぐ ・ 周期そろえ",
    );
    expect(joinSummary(join({ mode: "simple" }))).toContain("単純クロスフェード");
  });
});
