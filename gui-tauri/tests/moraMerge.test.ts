/**
 * Reproduction for the over-split naming bug ("うんざりしてない": 8 mora but
 * 9 candidates). selftest.py is not editable under the hub-impl permissions, so
 * the core case is pinned here and runs through the real core.py via python.
 */
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const repoRoot = fileURLToPath(new URL("../..", import.meta.url));

type MergeResult = {
  names: string[];
  count: number;
  phonemes: string[];
  start: number;
  end: number;
  note: string;
};

function nameUnits(phonemeLists: string[][], lyrics: string): MergeResult {
  const script = `
import json, sys
sys.path.insert(0, ${JSON.stringify(repoRoot)})
import core
phonemes = json.loads(sys.argv[1])
units = [core.Unit("", p, i * 0.1, (i + 1) * 0.1) for i, p in enumerate(phonemes)]
out, note = core.name_units(units, sys.argv[2])
print(json.dumps({
    "names": [u.name for u in out],
    "count": len(out),
    "phonemes": out[6].phonemes if len(out) > 6 else [],
    "start": out[6].start if len(out) > 6 else 0.0,
    "end": out[6].end if len(out) > 6 else 0.0,
    "note": note,
}, ensure_ascii=False))
`;
  const raw = execFileSync("python", ["-c", script, JSON.stringify(phonemeLists), lyrics], {
    encoding: "utf8",
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  });
  return JSON.parse(raw) as MergeResult;
}

describe("core.name_units over-split merge", () => {
  it("folds the extra candidate instead of duplicating the previous name", () => {
    const result = nameUnits(
      [
        ["u"],
        ["N"],
        ["z", "a"],
        ["r", "i"],
        ["sh", "i"],
        ["t", "e"],
        ["n", "a"],
        ["a"],
        ["i"],
      ],
      "うんざりしてない",
    );
    expect(result.names).toEqual([...("うんざりしてない")]);
    expect(result.count).toBe(8);
    expect(result.phonemes).toEqual(["n", "a", "a"]);
    expect(result.start).toBeCloseTo(0.6, 6);
    expect(result.end).toBeCloseTo(0.8, 6);
    expect(result.note).toContain("合体");
    const names = result.names;
    expect(names.every((name, i) => i === 0 || name !== names[i - 1])).toBe(true);
  });

  it("folds two skips in a row into the same previous candidate", () => {
    const result = nameUnits(
      [
        ["u"],
        ["N"],
        ["z", "a"],
        ["r", "i"],
        ["sh", "i"],
        ["t", "e"],
        ["n", "a"],
        ["a"],
        ["a"],
        ["i"],
      ],
      "うんざりしてない",
    );
    expect(result.count).toBe(8);
    expect(result.phonemes).toEqual(["n", "a", "a", "a"]);
    expect(result.end).toBeCloseTo(0.9, 6);
  });

  it("keeps the plain count-equal assignment unchanged", () => {
    const result = nameUnits([["m", "a"], ["r", "u"], ["cl"]], "まるっ");
    expect(result.names).toEqual(["ま", "る", "っ"]);
    expect(result.count).toBe(3);
    expect(result.note).toBe("");
  });
});
