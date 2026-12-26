"""Synthetic check for the sidecar voice-brightness feature.

Run from the repo root:

    python tools/check_formant.py

No user material is used. It builds small synthetic vowel WAVs and voicebanks
in a temp folder, drives ``sidecar/onso_sidecar.py`` over JSON Lines, and
checks:

* ``db.build`` computes brightness and emits progress events;
* ``db.search`` adds ``bright`` and sorts it without pulling Nones forward;
* unchanged segments are not recomputed on the next search;
* a changed vowel segment is recomputed;
* a vowel segment starting at 0 s is measured;
* a missing source WAV stays blank and is measured once the WAV returns;
* 500 synthetic candidates: initial computation time.

Exit code 0 when every check passes, 1 otherwise.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import core  # noqa: E402


def _resonator(x, freq, bw, sr):
    r = math.exp(-math.pi * bw / sr)
    theta = 2 * math.pi * freq / sr
    b = 2 * r * math.cos(theta)
    c = -r * r
    a = 1 - b - c
    y = np.zeros_like(x)
    for n in range(len(x)):
        y[n] = a * x[n] + (b * y[n - 1] if n >= 1 else 0) + (c * y[n - 2] if n >= 2 else 0)
    return y


def make_vowel(path, formants, f0=150.0, sr=48000, seconds=0.30, gap=0.0):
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
    for freq in formants:
        y = _resonator(y, freq, 90.0, sr)
    y = y / (np.max(np.abs(y)) or 1.0) * 0.5
    pcm = (y * 32767).astype(np.int16).tobytes()
    if gap > 0:
        pcm += bytes(int(sr * gap) * 2)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)


def make_noise(path, sr=48000, seconds=0.30):
    rng = np.random.default_rng(7)
    y = rng.uniform(-0.3, 0.3, int(sr * seconds))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32767).astype(np.int16).tobytes())


def write_bank(folder, wav_path, units, name="test"):
    facts = core.read_wav(wav_path)
    bank = core.make_voicebank(facts, units, "", "synthetic", song="合成")
    path = os.path.join(folder, f"{name}.nama-voices.json")
    core.save_voicebank(path, bank)
    return path


class Sidecar:
    def __init__(self):
        exe = os.environ.get("ONSO_SIDECAR", "").strip()
        command = [exe] if exe else [sys.executable, os.path.join(ROOT, "sidecar", "onso_sidecar.py")]
        self.proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", cwd=ROOT,
        )
        self.next_id = 1

    def call(self, method, params=None):
        request_id = self.next_id
        self.next_id += 1
        payload = {"id": request_id, "method": method, "params": params or {}}
        self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        events = []
        while True:
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read()
                raise RuntimeError(f"sidecar closed: {err[-500:]}")
            message = json.loads(line)
            if "event" in message:
                events.append(message)
                continue
            if message.get("id") != request_id:
                continue
            if not message.get("ok"):
                raise RuntimeError(message.get("error"))
            return message["result"], events

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def check(value, message):
    if not value:
        raise AssertionError(message)


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="nama-formant-check-")
    side = Sidecar()
    try:
        folder = os.path.join(tmp, "banks")
        os.makedirs(folder)
        wav_a = os.path.join(tmp, "a.wav")
        wav_bright = os.path.join(tmp, "bright.wav")
        wav_noise = os.path.join(tmp, "noise.wav")
        make_vowel(wav_a, (800, 1200, 2800))
        make_vowel(wav_bright, (1100, 1650, 3800))
        make_noise(wav_noise)
        write_bank(folder, wav_a, [
            core.Unit("あ", ["a"], 0.02, 0.28, "checked", [0.02]),
            core.Unit("い", ["a"], 0.02, 0.05, "checked", [0.02]),  # too short
        ], "a")
        write_bank(folder, wav_bright, [
            core.Unit("あ", ["a"], 0.02, 0.28, "checked", [0.02]),
        ], "bright")
        write_bank(folder, wav_noise, [
            core.Unit("あ", ["a"], 0.02, 0.28, "checked", [0.02]),
        ], "noise")

        built, events = side.call("db.build", {"folders": [folder]})
        bright_events = [e for e in events if e["data"].get("phase") == "bright"]
        check(len(bright_events) >= 4, f"bright progress events: {len(bright_events)}")
        check(bright_events[-1]["data"]["done"] == bright_events[-1]["data"]["total"],
              f"bright progress did not finish: {bright_events[-1]}")

        rows_result, events = side.call("db.search", {"sort": "bright"})
        rows = rows_result["rows"]
        check(not [e for e in events if e["data"].get("phase") == "bright"],
              "unchanged segments were recomputed on search")
        values = [r["bright"] for r in rows]
        check(all("bright" in r for r in rows), "bright key missing")
        measured = [v for v in values if v is not None]
        missing = [v for v in values if v is None]
        check(len(measured) == 2 and len(missing) == 2, f"bright count: {values}")
        check(measured == sorted(measured), f"bright ascending: {values}")
        check(values[-2:] == [None, None], f"unmeasurable rows not last: {values}")
        high, low = measured[-1], measured[0]
        check(high > low, f"higher formant was not brighter: {values}")

        rows_desc, _ = side.call("db.search", {"sort": "bright", "descending": True})
        values_desc = [r["bright"] for r in rows_desc["rows"]]
        check(values_desc[:2] == [high, low] and values_desc[-2:] == [None, None],
              f"bright descending: {values_desc}")

        # Change one vowel segment only: exactly one unit is recomputed.
        bank_path = os.path.join(folder, "a.nama-voices.json")
        bank = core.load_voicebank(bank_path)
        bank["units"][0]["phoneme_starts"] = [0.04]
        bank["units"][0]["start"] = 0.04
        bank["units"][1]["start"] = 0.06
        bank["units"][1]["end"] = 0.08
        bank["units"][1]["phoneme_starts"] = [0.06]
        core.save_voicebank(bank_path, bank)
        built2, events2 = side.call("db.build", {"folders": [folder]})
        bright_events2 = [e for e in events2 if e["data"].get("phase") == "bright"]
        totals = [e["data"]["total"] for e in bright_events2]
        check(totals and max(totals) == 2, f"expected 2 changed rows, progress totals: {totals}")

        # Vowel segment starting at 0 s must still be measured.
        zero_dir = os.path.join(tmp, "zero")
        os.makedirs(zero_dir)
        zero_wav = os.path.join(zero_dir, "zero.wav")
        make_vowel(zero_wav, (800, 1200, 2800))
        write_bank(zero_dir, zero_wav, [
            core.Unit("あ", ["a"], 0.0, 0.28, "checked", [0.0]),
        ], "zero")
        side.call("db.build", {"folders": [zero_dir]})
        zero_rows, _ = side.call("db.search", {})
        zero_vals = {r["unit_id"]: r["bright"] for r in zero_rows["rows"]}
        check(zero_vals.get("u001") is not None,
              f"vowel starting at 0 s was not measured: {zero_vals}")

        # Missing source WAV: keep the row blank (not stored) and retry later.
        miss_dir = os.path.join(tmp, "missing")
        os.makedirs(miss_dir)
        miss_wav = os.path.join(miss_dir, "miss.wav")
        make_vowel(miss_wav, (800, 1200, 2800))
        write_bank(miss_dir, miss_wav, [
            core.Unit("あ", ["a"], 0.02, 0.28, "checked", [0.02]),
        ], "miss")
        moved_wav = os.path.join(tmp, "miss_moved.wav")
        os.replace(miss_wav, moved_wav)
        side.call("db.build", {"folders": [miss_dir]})
        miss_rows, _ = side.call("db.search", {})
        miss_vals = [r["bright"] for r in miss_rows["rows"]]
        check(miss_vals == [None], f"missing WAV was not blank: {miss_vals}")
        os.replace(moved_wav, miss_wav)
        miss_back, _ = side.call("db.search", {})
        miss_vals = [r["bright"] for r in miss_back["rows"]]
        check(len(miss_vals) == 1 and miss_vals[0] is not None,
              f"brightness was not recomputed after the WAV returned: {miss_vals}")

        # 500 synthetic candidates from one tiled WAV.
        big_dir = os.path.join(tmp, "big")
        os.makedirs(big_dir)
        big_wav = os.path.join(tmp, "big.wav")
        make_vowel(big_wav, (800, 1200, 2800), seconds=0.18, gap=0.07)
        with wave.open(big_wav, "rb") as w:
            pcm = w.readframes(w.getnframes())
        tile_frames = int(w.getframerate() * 0.25)
        with wave.open(big_wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(pcm * 500)
        units = []
        for i in range(500):
            start = i * 0.25 + 0.01
            units.append(core.Unit("あ", ["a"], start, start + 0.16, "checked", [start]))
        write_bank(big_dir, big_wav, units, "big")

        t0 = time.perf_counter()
        built_big, big_events = side.call("db.build", {"folders": [big_dir]})
        elapsed = time.perf_counter() - t0
        big_bright = [e for e in big_events if e["data"].get("phase") == "bright"]
        check(big_bright and big_bright[-1]["data"]["total"] == 500,
              f"500-unit progress: {big_bright[-1] if big_bright else None}")
        print(f"500 synthetic candidates: initial db.build {elapsed:.2f}s")
        print(f"values: low={low}, high={high}")
        print("PASS")
        return 0
    finally:
        side.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print(f"FAIL: {exc}")
        sys.exit(1)
