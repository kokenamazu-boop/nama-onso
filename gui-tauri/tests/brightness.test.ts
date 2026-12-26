import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const repoRoot = fileURLToPath(new URL("../..", import.meta.url));

type BrightnessResult = {
  a: number | null;
  brightA: number | null;
  highA: number | null;
  pitchLow: number | null;
  pitchHigh: number | null;
  short: number | null;
  noise: number | null;
};

function measureSynthetic(): BrightnessResult {
  const script = `
import json, math, os, shutil, sys, tempfile, wave
import numpy as np
sys.path.insert(0, ${JSON.stringify(repoRoot)})
sys.path.insert(0, os.path.join(${JSON.stringify(repoRoot)}, "sidecar"))
import formant

def resonator(x, f, bw, sr):
    r = math.exp(-math.pi * bw / sr)
    theta = 2 * math.pi * f / sr
    b = 2 * r * math.cos(theta)
    c = -r * r
    a = 1 - b - c
    y = np.zeros_like(x)
    for n in range(len(x)):
        y[n] = a * x[n] + (b * y[n-1] if n >= 1 else 0) + (c * y[n-2] if n >= 2 else 0)
    return y

def make_vowel(path, formants, f0=150.0, sr=48000, seconds=0.35):
    n = int(sr * seconds)
    src = np.zeros(n)
    period = sr / f0
    phase = 0.0
    for i in range(n):
        phase += 1.0 / period
        if phase >= 1.0:
            phase -= 1.0
            src[i] = 1.0
    src = np.convolve(src, np.ones(8) / 8, mode="same")
    y = src
    for f in formants:
        y = resonator(y, f, 90.0, sr)
    y = y / (np.max(np.abs(y)) or 1.0) * 0.5
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32767).astype(np.int16).tobytes())

def make_noise(path, sr=48000, seconds=0.35):
    rng = np.random.default_rng(12345)
    y = rng.uniform(-0.3, 0.3, int(sr * seconds))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32767).astype(np.int16).tobytes())

tmp = tempfile.mkdtemp(prefix="nama-bright-test-")
try:
    files = {}
    for name, formants, f0 in (
        ("a", (800, 1200, 2800), 150.0),
        ("bright", (950, 1450, 3300), 150.0),
        ("high", (1100, 1650, 3800), 150.0),
        ("pitch_low", (800, 1200, 2800), 150.0),
        ("pitch_high", (800, 1200, 2800), 220.0),
    ):
        path = os.path.join(tmp, name + ".wav")
        make_vowel(path, formants, f0=f0)
        files[name] = path
    noise = os.path.join(tmp, "noise.wav")
    make_noise(noise)
    def m(name):
        return formant.measure(files[name], 0.05, 0.30)
    print(json.dumps({
        "a": m("a"),
        "brightA": m("bright"),
        "highA": m("high"),
        "pitchLow": m("pitch_low"),
        "pitchHigh": m("pitch_high"),
        "short": formant.measure(files["a"], 0.05, 0.07),
        "noise": formant.measure(noise, 0.05, 0.30),
    }))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
`;
  const raw = execFileSync("python", ["-c", script], {
    encoding: "utf8",
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  });
  return JSON.parse(raw) as BrightnessResult;
}

describe("voice brightness (formant geometric mean)", () => {
  const values = measureSynthetic();

  it("increases with higher formant settings", () => {
    expect(values.a).not.toBeNull();
    expect(values.brightA).not.toBeNull();
    expect(values.highA).not.toBeNull();
    expect(values.brightA!).toBeGreaterThan(values.a!);
    expect(values.highA!).toBeGreaterThan(values.brightA!);
  });

  it("barely moves when only the pitch changes", () => {
    expect(values.pitchLow).not.toBeNull();
    expect(values.pitchHigh).not.toBeNull();
    const mean = (values.pitchLow! + values.pitchHigh!) / 2;
    expect(Math.abs(values.pitchLow! - values.pitchHigh!) / mean).toBeLessThan(0.05);
  });

  it("returns null for unvoiced or too-short segments", () => {
    expect(values.short).toBeNull();
    expect(values.noise).toBeNull();
  });
});
