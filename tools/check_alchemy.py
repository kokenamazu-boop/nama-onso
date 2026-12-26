"""Synthetic test + quality check for the phoneme-alchemy engine.

Run from the repo root:

    python tools/check_alchemy.py

No user material is used: every WAV is generated here (44.1/48 kHz synthetic
consonants and formant vowels). The script

* drives ``sidecar/onso_sidecar.py`` over JSON Lines for the API contract;
* checks candidate filtering (consonant / vowel sides, hidden rows, missing
  ``phoneme_starts``, missing consonant message, ``ん``/``っ`` rejected);
* checks preview WAV format and save layout (``<folder>/alchemy/`` WAV,
  bank JSON directly under ``<folder>``, 錬成 song/tag, original candidates
  recorded, sequential names, original WAVs unchanged, searchable after
  ``db.build``);
* measures the consonant level ratio against the original material (fix 1);
* measures the largest sample-to-sample step around the join (click check);
* compares stage A vs a plain crossfade against a genuine sound that exists in
  the DB on 16 synthetic morae (spectral distance).

Exit code 0 when every check passes, 1 otherwise.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "sidecar"))
import core  # noqa: E402
import db  # noqa: E402
import export_audio  # noqa: E402
import alchemy  # noqa: E402

SR = 48000
F0 = 150.0

# F1/F2/F3 targets (Hz) for the five vowels.
VOWEL_FORMANTS = {
    "a": ((800.0, 1200.0, 2800.0), 90.0),
    "i": ((300.0, 2300.0, 3000.0), 90.0),
    "u": ((350.0, 1300.0, 2600.0), 90.0),
    "e": ((500.0, 1900.0, 2700.0), 90.0),
    "o": ((500.0, 900.0, 2600.0), 90.0),
}

PLOSIVES = {"k", "g", "t", "d", "p", "b", "ky", "gy", "py", "by", "ty", "dy"}
FRICATIVES = {"s", "sh", "z", "j", "h", "f", "hy"}
AFFRICATES = {"ts", "ch"}
NASALS = {"m", "n", "N", "my", "ny"}
SEMIVOWELS = {"y", "w", "r", "ry"}

# Consonant coarticulation: F1/F2 multipliers at the very start of the vowel.
COARTICULATION = {
    "k": (1.00, 1.12), "g": (1.00, 1.10),
    "ky": (0.95, 1.18), "gy": (0.95, 1.15),
    "t": (1.05, 1.10), "d": (1.05, 1.08),
    "p": (1.00, 0.95), "b": (1.00, 0.96),
    "s": (1.02, 1.06), "sh": (0.95, 1.20),
    "z": (1.02, 1.05), "j": (0.95, 1.18),
    "ts": (1.00, 1.05), "ch": (0.96, 1.16),
    "h": (1.00, 1.00), "f": (0.98, 0.98),
    "m": (0.95, 0.92), "n": (0.98, 0.94), "N": (0.98, 0.94),
    "y": (1.00, 1.08), "w": (1.00, 0.90),
    "r": (1.00, 1.04),
}


def _formant_env(freqs, formants, bw):
    env = np.zeros_like(freqs, dtype=np.float64)
    for fk in formants:
        if fk <= 0:
            continue
        denom = np.sqrt((1.0 - (freqs / fk) ** 2) ** 2
                        + (freqs * bw / (fk * fk)) ** 2)
        env += 1.0 / np.maximum(denom, 1e-6)
    return np.maximum(env, 1e-4)


def _harmonic_signal(seconds, formants, bw, f0, sr, phase0=0.0, max_hz=7500.0):
    n = max(1, int(round(sr * seconds)))
    t = np.arange(n, dtype=np.float64) / sr
    freqs = np.array([h * f0 for h in range(1, int(max_hz / f0) + 1)])
    amps = _formant_env(freqs, formants, bw) / np.sqrt(np.arange(1, freqs.size + 1))
    out = np.zeros(n, dtype=np.float64)
    for idx, (freq, amp) in enumerate(zip(freqs, amps), start=1):
        out += amp * np.sin(2.0 * math.pi * freq * t + phase0 * idx)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 1e-9:
        out = out / peak
    return out


def _band_noise(n, sr, lo, hi, seed):
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    mask = (freqs >= lo) & (freqs <= hi)
    spec = spec * mask
    y = np.fft.irfft(spec, n)
    peak = float(np.max(np.abs(y))) if y.size else 0.0
    if peak > 1e-9:
        y = y / peak
    return y


def _fade_edges(signal, sr, ms=3.0):
    n = int(sr * ms / 1000.0)
    if n <= 0 or signal.size <= 2 * n:
        return signal
    ramp = np.linspace(0.0, 1.0, n)
    out = signal.copy()
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


def make_mora(cons, vowel, seed, sr=SR, f0=F0):
    """Return (samples, vowel_start_seconds) for one synthetic CV mora."""
    formants, bw = VOWEL_FORMANTS[vowel]
    # Coarticulated onset formants.
    mult = COARTICULATION.get(cons, (1.0, 1.0))
    onset_formants = (formants[0] * mult[0], formants[1] * mult[1], formants[2])
    phase0 = (seed % 17) * 0.11
    vowel_seconds = 0.190
    steady = _harmonic_signal(vowel_seconds, formants, bw, f0, sr, phase0=phase0)
    onset = _harmonic_signal(vowel_seconds, onset_formants, bw, f0, sr, phase0=phase0)
    t = np.arange(steady.size) / sr
    onset_w = np.exp(-t / 0.022)
    vowel = (onset * onset_w + steady * (1.0 - onset_w)) * 0.32
    # Smooth vowel edges a little (release only; onset joins the consonant).
    rel = int(sr * 0.012)
    if vowel.size > rel:
        vowel[-rel:] *= np.linspace(1.0, 0.0, rel)

    if cons in PLOSIVES:
        closure_s = 0.032
        closure = _band_noise(int(sr * closure_s), sr, 100.0, 900.0, seed + 1) * 0.004
        burst = _band_noise(int(sr * 0.010), sr, 900.0, 5200.0, seed + 2) * 0.42
        # Slight aspiration before the vowel.
        asp = _band_noise(int(sr * 0.010), sr, 600.0, 4000.0, seed + 3) * 0.09
        cons_part = np.concatenate([closure, burst, asp])
        if cons in {"g", "d", "b", "gy", "by", "dy"}:
            # Voiced plosive: low-frequency voice bar in the closure.
            t_c = np.arange(closure.size) / sr
            cons_part[:closure.size] += 0.03 * np.sin(2 * math.pi * 90.0 * t_c)
    elif cons in AFFRICATES:
        closure = _band_noise(int(sr * 0.014), sr, 100.0, 700.0, seed + 4) * 0.005
        burst = _band_noise(int(sr * 0.008), sr, 1200.0, 5500.0, seed + 5) * 0.35
        fric = _band_noise(int(sr * 0.034), sr, 1800.0, 6500.0, seed + 6) * 0.20
        cons_part = np.concatenate([closure, burst, fric])
    elif cons in FRICATIVES:
        bands = {
            "s": (3800.0, 7600.0), "sh": (2200.0, 5200.0), "z": (3400.0, 7000.0),
            "j": (2000.0, 4800.0), "h": (600.0, 3600.0), "f": (1200.0, 4200.0),
            "hy": (1600.0, 4600.0),
        }
        lo, hi = bands.get(cons, (1500.0, 5000.0))
        fric = _band_noise(int(sr * 0.060), sr, lo, hi, seed + 7) * 0.22
        if cons in {"z", "j"}:
            t_f = np.arange(fric.size) / sr
            fric += 0.035 * np.sin(2 * math.pi * 110.0 * t_f)
        # Fade the end of the fricative so the vowel onset starts cleanly.
        end = int(sr * 0.006)
        if fric.size > end:
            fric[-end:] *= np.linspace(1.0, 0.6, end)
        cons_part = fric
    elif cons in NASALS:
        n_form = {"m": (280.0, 1100.0, 2400.0), "n": (320.0, 1400.0, 2600.0),
                  "N": (320.0, 1300.0, 2500.0)}
        form = n_form.get(cons, (300.0, 1200.0, 2500.0))
        cons_part = _harmonic_signal(0.058, form, 110.0, f0, sr, phase0=phase0) * 0.12
    elif cons in SEMIVOWELS:
        s_form = {
            "y": (350.0, 2200.0, 3000.0), "w": (330.0, 900.0, 2300.0),
            "r": (450.0, 1400.0, 2500.0),
        }
        form = s_form.get(cons, (400.0, 1500.0, 2600.0))
        cons_part = _harmonic_signal(0.052, form, 100.0, f0, sr, phase0=phase0) * 0.16
    else:
        cons_part = _band_noise(int(sr * 0.045), sr, 800.0, 4500.0, seed + 8) * 0.12

    cons_part = _fade_edges(cons_part, sr, ms=1.5)
    vowel = _fade_edges(vowel, sr, ms=1.5)
    # Short micro-fade at the very end of the vowel only; the join itself is
    # continuous (the crossfade handles it).
    total = np.concatenate([cons_part, vowel])
    peak = float(np.max(np.abs(total)))
    if peak > 0.98:
        total = total * (0.98 / peak)
    return total, cons_part.size / float(sr)


def make_bank(folder, name, items, sr=SR, f0=F0, seed_base=100, gap=0.070):
    """Write one WAV with one unit per item: (kana, cons, vowel)."""
    pieces = []
    units = []
    cursor = 0.0
    for index, (kana, cons, vowel) in enumerate(items):
        samples, vowel_start = make_mora(cons, vowel, seed_base + index * 13, sr, f0)
        pieces.append(samples)
        pieces.append(np.zeros(int(sr * gap)))
        start = cursor
        end = start + samples.size / float(sr)
        units.append(core.Unit(kana, [cons, vowel], round(start, 6), round(end, 6),
                               "checked", [round(start, 6), round(start + vowel_start, 6)]))
        cursor += (samples.size / float(sr)) + gap
    full = np.concatenate(pieces)
    peak = float(np.max(np.abs(full)))
    if peak > 0.99:
        full = full * (0.99 / peak)
    pcm = np.clip(np.round(full * 32767.0), -32768, 32767).astype("<i2").tobytes()
    wav_path = os.path.join(folder, f"{name}.wav")
    os.makedirs(folder, exist_ok=True)
    with wave.open(wav_path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(pcm)
    facts = core.read_wav(wav_path)
    midi = 69.0 + 12.0 * math.log2(f0 / 440.0)
    pitches = [{"midi": round(midi, 2), "hz": f0, "strength": 0.9} for _ in units]
    bank = core.make_voicebank(facts, units, "", "synthetic", pitches, song="合成")
    bank_path = os.path.join(folder, f"{name}.nama-voices.json")
    core.save_voicebank(bank_path, bank)
    return wav_path, bank_path


def write_samples_bank(folder, name, entries, sr=SR, f0=F0):
    """Write one 16-bit WAV + bank from pre-made arrays.

    ``entries`` is a list of ``(kana, phonemes, samples, phoneme_starts_rel)``.
    """
    pieces = []
    units = []
    cursor = 0.0
    for kana, phonemes, samples, starts_rel in entries:
        pieces.append(samples)
        pieces.append(np.zeros(int(sr * 0.070)))
        start = cursor
        end = start + samples.size / float(sr)
        units.append(core.Unit(kana, list(phonemes), round(start, 6), round(end, 6),
                               "checked", [round(start + s, 6) for s in starts_rel]))
        cursor = end + 0.070
    full = np.concatenate(pieces)
    peak = float(np.max(np.abs(full)))
    if peak > 0.99:
        full = full * (0.99 / peak)
    pcm = np.clip(np.round(full * 32767.0), -32768, 32767).astype("<i2").tobytes()
    os.makedirs(folder, exist_ok=True)
    wav_path = os.path.join(folder, f"{name}.wav")
    with wave.open(wav_path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(pcm)
    facts = core.read_wav(wav_path)
    midi = 69.0 + 12.0 * math.log2(f0 / 440.0)
    pitches = [{"midi": round(midi, 2), "hz": f0, "strength": 0.9} for _ in units]
    bank = core.make_voicebank(facts, units, "", "synthetic", pitches, song="合成")
    bank_path = os.path.join(folder, f"{name}.nama-voices.json")
    core.save_voicebank(bank_path, bank)
    return wav_path, bank_path


def check_cons_level(folder):
    """Fix 1: consonant level follows the vowel-segment ratio, not the piece RMS."""
    os.makedirs(folder, exist_ok=True)
    total, vowel_start = make_mora("k", "a", 3101)
    vowel_idx = int(round(vowel_start * SR))
    cons_arr = total.copy()
    cons_arr[:vowel_idx] *= 0.15
    cons_vowel_arr = cons_arr[vowel_idx:]

    def rms(x):
        return float(np.sqrt(np.mean(x * x))) if x.size else 0.0

    original_ratio = rms(cons_arr[:vowel_idx]) / rms(cons_vowel_arr)

    v_total, v_split = make_mora("k", "a", 3307)
    v_cut = int(round(v_split * SR))
    vowel_clip = v_total[v_cut:]
    vowel_clip = vowel_clip.copy()
    ramp = np.linspace(0.0, 1.0, int(SR * 0.003))
    vowel_clip[:ramp.size] *= ramp
    half_clip = vowel_clip * 0.5

    _, cons_bank = write_samples_bank(folder, "level_cons", [
        ("か", ["k", "a"], cons_arr, [0.0, vowel_start]),
    ])
    _, vowel_bank_full = write_samples_bank(folder, "level_vowel_full", [
        ("あ", ["a"], vowel_clip, [0.0]),
    ])
    _, vowel_bank_half = write_samples_bank(folder, "level_vowel_half", [
        ("あ", ["a"], half_clip, [0.0]),
    ])

    conn = db.connect(os.path.join(folder, db.DB_DEFAULT))
    try:
        db.index_folders(conn, [folder])
        cons_ref = {"bank_path": cons_bank, "unit_id": "u001"}
        full_ref = {"bank_path": vowel_bank_full, "unit_id": "u001"}
        half_ref = {"bank_path": vowel_bank_half, "unit_id": "u001"}

        def synth(vowel_ref, mode="alchemy"):
            return alchemy.synthesize(conn, {
                "kana": "か", "cons": cons_ref, "vowel": vowel_ref,
                "crossfade_ms": 20, "mode": mode,
            })

        full = synth(full_ref)
        sr_out = export_audio.EXPORT_SAMPLE_RATE
        v_idx = int(round(full["vowel_start"] * sr_out))
        out = full["samples"]
        out_ratio = rms(out[:v_idx]) / rms(out[v_idx:])
        check(abs(out_ratio - original_ratio) <= 0.20 * original_ratio,
              f"consonant/vowel RMS ratio drifted: before={original_ratio:.4f} "
              f"after={out_ratio:.4f} gain={full['join']['gain']}")
        print(f"  consonant level: original ratio={original_ratio:.4f} "
              f"synthesized ratio={out_ratio:.4f} gain={full['join']['gain']:.3f}")

        half = synth(half_ref)
        half_out = half["samples"]
        half_v_idx = int(round(half["vowel_start"] * sr_out))
        cons_full = rms(out[:v_idx])
        cons_half = rms(half_out[:half_v_idx])
        ratio_half = cons_half / cons_full if cons_full > 1e-9 else 0.0
        check(0.40 <= ratio_half <= 0.60,
              f"halving the vowel side did not halve the consonant: {ratio_half:.3f} "
              f"(gain full={full['join']['gain']} half={half['join']['gain']})")
        print(f"  vowel side halved: consonant level x{ratio_half:.3f}")

        # Short consonant-side vowel segment: keep gain at 1.0 instead of guessing.
        short_total, short_split = make_mora("k", "a", 3501)
        short_idx = int(round(short_split * SR))
        tiny = short_total[: short_idx + 1]
        _, tiny_bank = write_samples_bank(folder, "level_tiny_vowel", [
            ("か", ["k", "a"], tiny, [0.0, short_split]),
        ])
        tiny_ref = {"bank_path": tiny_bank, "unit_id": "u001"}
        db.index_folders(conn, [folder])
        # A very short vowel is rejected by _idx (<2 samples) -> gain stays 1.0.
        tiny_res = alchemy.synthesize(conn, {
            "kana": "か", "cons": tiny_ref, "vowel": full_ref,
            "crossfade_ms": 20, "mode": "alchemy",
        })
        check(abs(tiny_res["join"]["gain"] - 1.0) < 1e-6,
              f"short vowel segment changed the gain: {tiny_res['join']['gain']}")
    finally:
        conn.close()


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

    def call_error(self, method, params=None):
        try:
            self.call(method, params)
        except RuntimeError as exc:
            return str(exc)
        raise AssertionError(f"{method} should have failed")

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


def sha256(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def read_float44(path, t0=0.0, t1=None):
    with wave.open(path, "rb") as handle:
        sr = handle.getframerate()
        duration = handle.getnframes() / float(sr)
    if t1 is None:
        t1 = duration
    samples, sr = export_audio.read_clip(path, t0, t1)
    arr = np.asarray(samples, dtype=np.float64)
    if sr != export_audio.EXPORT_SAMPLE_RATE:
        if getattr(export_audio, "np", None) is not None:
            arr = np.asarray(export_audio._resample_np(arr, sr), dtype=np.float64)
        else:
            arr = np.asarray(export_audio._resample_py(arr.tolist(), sr), dtype=np.float64)
    return arr


def log_spectral_distance(a, b):
    """Average frame-wise log-magnitude spectral distance (60..8000 Hz)."""
    n = min(a.size, b.size)
    if n < 512:
        return float("inf")
    frame = 1024
    hop = 256
    window = np.hanning(frame)
    freqs = np.fft.rfftfreq(frame, d=1.0 / export_audio.EXPORT_SAMPLE_RATE)
    mask = (freqs >= 60.0) & (freqs <= 8000.0)
    total = 0.0
    count = 0
    pos = 0
    while pos + frame <= n:
        sa = np.abs(np.fft.rfft((a[pos:pos + frame] - np.mean(a[pos:pos + frame])) * window))
        sb = np.abs(np.fft.rfft((b[pos:pos + frame] - np.mean(b[pos:pos + frame])) * window))
        la = np.log(sa[mask] + 1e-9)
        lb = np.log(sb[mask] + 1e-9)
        total += float(np.sqrt(np.mean((la - lb) ** 2)))
        count += 1
        pos += hop
    return total / max(1, count)


# The 16 evaluation targets: (kana, consonant, vowel).
TARGETS = [
    ("か", "k", "a"), ("き", "k", "i"), ("く", "k", "u"), ("け", "k", "e"),
    ("こ", "k", "o"), ("が", "g", "a"), ("し", "sh", "i"), ("さ", "s", "a"),
    ("た", "t", "a"), ("な", "n", "a"), ("は", "h", "a"), ("ま", "m", "a"),
    ("ら", "r", "a"), ("や", "y", "a"), ("わ", "w", "a"), ("ぱ", "p", "a"),
]
# Vowel-side partner (same vowel, different consonant) for each target.
PARTNERS = {
    "か": ("さ", "s", "a"), "き": ("し", "sh", "i"), "く": ("つ", "ts", "u"),
    "け": ("せ", "s", "e"), "こ": ("そ", "s", "o"), "が": ("た", "t", "a"),
    "し": ("き", "k", "i"), "さ": ("か", "k", "a"), "た": ("か", "k", "a"),
    "な": ("ま", "m", "a"), "は": ("か", "k", "a"), "ま": ("な", "n", "a"),
    "ら": ("か", "k", "a"), "や": ("か", "k", "a"), "わ": ("か", "k", "a"),
    "ぱ": ("か", "k", "a"),
}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    tmp = tempfile.mkdtemp(prefix="nama-alchemy-check-")
    side = Sidecar()
    try:
        main_folder = os.path.join(tmp, "main")
        os.makedirs(main_folder)
        source_items = list(TARGETS) + [p for p in PARTNERS.values()]
        # de-duplicate while keeping order
        seen = set()
        unique_source = []
        for item in source_items:
            if item[0] not in seen:
                seen.add(item[0])
                unique_source.append(item)
        real_wav, real_bank = make_bank(main_folder, "real", list(TARGETS), seed_base=10)
        source_wav, source_bank = make_bank(main_folder, "source", unique_source, seed_base=700)

        # Extra banks for edge cases: a consonant candidate without
        # phoneme_starts, and a hidden candidate.
        edge_folder = os.path.join(tmp, "edge")
        os.makedirs(edge_folder)
        edge_wav, edge_bank = make_bank(edge_folder, "edge", [
            ("か", "k", "a"), ("きゃ", "ky", "a"),
        ], seed_base=1500)
        # Strip phoneme_starts from the first unit in the edge bank.
        edge_data = core.load_voicebank(edge_bank)
        edge_data["units"][0]["phoneme_starts"] = []
        core.save_voicebank(edge_bank, edge_data)

        # Hash every source file before anything can write.
        protected = {}
        for folder in (main_folder, edge_folder):
            for entry in os.listdir(folder):
                path = os.path.join(folder, entry)
                if os.path.isfile(path) and entry.endswith((".wav", ".nama-voices.json")):
                    protected[path] = sha256(path)

        built, events = side.call("db.build", {"folders": [main_folder, edge_folder]})
        check(built["units_total"] >= len(TARGETS) + len(unique_source) + 2,
              f"db build units: {built}")

        # --- candidates: か ------------------------------------------------
        result, _ = side.call("alchemy.candidates", {"kana": "か"})
        check(result["cons"] == "k" and result["vowel"] == "a", f"parse か: {result}")
        check(result["cons_candidates"] and result["vowel_candidates"], "candidates empty for か")
        cons_rows = result["cons_candidates"]
        vowel_rows = result["vowel_candidates"]
        check(all(r["cons"] == "k" for r in cons_rows), "consonant side has another consonant")
        check(all(r["vowel"] == "a" for r in vowel_rows), "vowel side has another vowel")
        check(all(r["bank_path"] != edge_bank for r in cons_rows),
              "candidate without phoneme_starts used on consonant side")

        # Hidden rows are excluded.
        hide_ref = {"bank_path": source_bank, "unit_id": "u001"}
        side.call("db.set_flags", {"rows": [hide_ref], "hidden": True})
        after_hide, _ = side.call("alchemy.candidates", {"kana": "か"})
        hidden_ids = {r["unit_id"] for r in after_hide["cons_candidates"]
                      if r["bank_path"] == source_bank}
        check("u001" not in hidden_ids, "hidden consonant candidate was listed")
        side.call("db.set_flags", {"rows": [hide_ref], "hidden": False})

        # Favourite first; then pitch difference to the other side, brightness
        # difference. Use a fixed vowel reference to check the ordering.
        favorite_ref = next(r for r in cons_rows if r["bank_path"] == source_bank
                            and r["unit_id"] == "u001")
        side.call("db.set_flags", {"rows": [favorite_ref], "favorite": True})
        first_vowel = vowel_rows[0]
        ranked, _ = side.call("alchemy.candidates", {
            "kana": "か", "cons_ref": favorite_ref, "vowel_ref": first_vowel})
        check(ranked["cons_candidates"][0]["bank_path"] == source_bank
              and ranked["cons_candidates"][0]["unit_id"] == "u001",
              "favourite candidate is not first")
        ref_midi = favorite_ref["midi"]
        ref_bright = favorite_ref["bright"]
        expected = sorted(
            ranked["vowel_candidates"],
            key=lambda r: (
                0 if r["favorite"] else 1,
                abs(r["midi"] - ref_midi) if r["midi"] is not None and ref_midi is not None else float("inf"),
                abs(r["bright"] - ref_bright) if r["bright"] is not None and ref_bright is not None else float("inf"),
                0 if r["vowel"] == "a" else 1,
                r["display"], r["unit_id"],
            ),
        )
        check([(r["bank_path"], r["unit_id"]) for r in ranked["vowel_candidates"]]
              == [(r["bank_path"], r["unit_id"]) for r in expected],
              "vowel candidates are not sorted by favourite/pitch/brightness")
        # Put the favourite flag back.
        side.call("db.set_flags", {"rows": [favorite_ref], "favorite": False})

        # Missing consonant: で (d is not in any bank).
        missing, _ = side.call("alchemy.candidates", {"kana": "で"})
        check(missing["cons_empty"] and not missing["cons_candidates"],
              "missing consonant did not return an empty consonant list")
        check(missing["message"], "missing consonant did not explain itself")
        # Non CV input: ん and っ must be rejected as out of scope.
        for bad in ("ん", "っ"):
            err = side.call_error("alchemy.candidates", {"kana": bad})
            check("対象外" in err or "子音" in err, f"{bad} error message: {err}")

        # --- preview format ------------------------------------------------
        cons_ref = next(r for r in cons_rows
                        if r["bank_path"] == source_bank and r["unit_id"] == "u001")
        vowel_ref = next(r for r in vowel_rows
                         if r["bank_path"] == source_bank and r["unit_id"] != "u001")
        preview, _ = side.call("alchemy.preview", {
            "kana": "か", "cons": cons_ref, "vowel": vowel_ref, "crossfade_ms": 20})
        check(os.path.isfile(preview["path"]), "preview WAV missing")
        with wave.open(preview["path"], "rb") as handle:
            check(handle.getframerate() == 44100, "preview sample rate")
            check(handle.getnchannels() == 1, "preview channels")
            check(handle.getsampwidth() == 3, "preview bit depth")
            preview_seconds = handle.getnframes() / float(handle.getframerate())
        check(preview_seconds > 0.05, f"preview too short: {preview_seconds}")
        check(preview["join"]["crossfade_ms"] >= 5.0, f"crossfade too short: {preview['join']}")
        for crossfade_ms in (5, 60):
            boundary, _ = side.call("alchemy.preview", {
                "kana": "か", "cons": cons_ref, "vowel": vowel_ref,
                "crossfade_ms": crossfade_ms})
            check(os.path.isfile(boundary["path"]), f"preview missing for {crossfade_ms}ms")
            check(5.0 <= boundary["join"]["crossfade_ms"] <= 60.0,
                  f"crossfade out of range for {crossfade_ms}ms: {boundary['join']}")
        err = side.call_error("alchemy.preview", {
            "kana": "か", "cons": cons_ref, "vowel": vowel_ref, "crossfade_ms": 4})
        check("クロスフェード" in err, f"bad crossfade error: {err}")

        # --- click check on the join --------------------------------------
        audio = read_float44(preview["path"])
        join = preview["join"]
        sr = 44100.0
        margin = int(0.010 * sr)
        lo = max(1, int(join["join_output_start"] * sr) - margin)
        hi = min(audio.size - 1, int(join["join_output_end"] * sr) + margin)
        diffs = np.abs(np.diff(audio))
        join_max = float(np.max(diffs[lo:hi])) if hi > lo else 0.0
        whole_max = float(np.max(diffs)) if diffs.size else 0.0
        # A click would be a step much larger than the waveform's own slope.
        check(join_max <= max(whole_max * 1.5, 0.02),
              f"click at join: join_max={join_max:.5f} whole_max={whole_max:.5f}")

        # --- save layout / tags / searchable after db.build ----------------
        saved, _ = side.call("alchemy.save", {
            "kana": "か", "cons": cons_ref, "vowel": vowel_ref, "crossfade_ms": 20})
        check(os.path.dirname(saved["wav_path"]) == os.path.join(main_folder, "alchemy"),
              f"WAV not under alchemy/: {saved['wav_path']}")
        check(os.path.dirname(saved["bank_path"]) == main_folder,
              f"bank JSON not directly under folder: {saved['bank_path']}")
        check(os.path.isfile(saved["wav_path"]) and os.path.isfile(saved["bank_path"]),
              "saved files missing")
        with wave.open(saved["wav_path"], "rb") as handle:
            check(handle.getframerate() == 44100 and handle.getnchannels() == 1
                  and handle.getsampwidth() == 3, "saved WAV format")
        bank = core.load_voicebank(saved["bank_path"])
        check(bank.get("song") == "錬成", f"song: {bank.get('song')}")
        alchemy_meta = bank.get("alchemy") or {}
        check(alchemy_meta.get("consonant", {}).get("bank_path") == source_bank
              and alchemy_meta.get("consonant", {}).get("unit_id") == cons_ref["unit_id"],
              "saved JSON did not record the consonant candidate")
        check(alchemy_meta.get("vowel", {}).get("bank_path") == source_bank
              and alchemy_meta.get("vowel", {}).get("unit_id") == vowel_ref["unit_id"],
              "saved JSON did not record the vowel candidate")
        check(alchemy_meta.get("method") == "stage-a", "saved method not stage-a")
        unit = bank["units"][0]
        check(unit["name"] == "か" and unit["phonemes"] == "k a", f"saved unit: {unit}")
        check(len(unit["phoneme_starts"]) == 2 and unit["phoneme_starts"][0] <= unit["phoneme_starts"][1]
              and unit["phoneme_starts"][1] < unit["end"],
              f"saved phoneme_starts: {unit['phoneme_starts']}")
        check(unit["phoneme_starts"][0] == 0.0, "saved unit does not start at 0")
        # Same name must get a sequential name and not overwrite the first.
        first_hash = sha256(saved["wav_path"])
        first_bank_hash = sha256(saved["bank_path"])
        saved2, _ = side.call("alchemy.save", {
            "kana": "か", "cons": cons_ref, "vowel": vowel_ref, "crossfade_ms": 20})
        check(saved2["wav_path"] != saved["wav_path"]
              and saved2["bank_path"] != saved["bank_path"], "second save overwrote the name")
        check(sha256(saved["wav_path"]) == first_hash
              and sha256(saved["bank_path"]) == first_bank_hash,
              "second save changed the first files")

        # Original material and all pre-existing JSONs must be byte-identical.
        for path, digest in protected.items():
            check(os.path.isfile(path) and sha256(path) == digest,
                  f"source material changed: {os.path.basename(path)}")

        built2, _ = side.call("db.build", {"folders": [main_folder, edge_folder]})
        check(built2["banks"] >= 2, f"rebuild after save: {built2}")
        found, _ = side.call("db.search", {"name": "か", "song": "錬成", "tags": "錬成"})
        rows = found["rows"]
        check(any(r["source"] == saved["wav_path"] for r in rows),
              "saved WAV not searchable after db.build")
        check(any(r["source"] == saved2["wav_path"] for r in rows),
              "second saved WAV not searchable after db.build")
        check(all(r["song"] == "錬成" and "錬成" in (r["tags"] or "") for r in rows
                  if r["source"] in (saved["wav_path"], saved2["wav_path"])),
              "saved rows lost song/tag")

        # --- fix 1: consonant level follows the vowel-segment ratio -------
        check_cons_level(os.path.join(tmp, "level"))

        # --- quality comparison: stage A vs plain crossfade ---------------
        conn = db.connect(os.path.join(main_folder, db.DB_DEFAULT))
        try:
            db.index_folders(conn, [main_folder, edge_folder])
            # Resolve refs in the source bank by name.
            source_units = {}
            source_data = core.load_voicebank(source_bank)
            for item in source_data["units"]:
                source_units[item["name"]] = item["id"]
            real_units = {}
            real_data = core.load_voicebank(real_bank)
            for item in real_data["units"]:
                real_units[item["name"]] = item

            rows_a = []
            rows_b = []
            for kana, cons, vowel in TARGETS:
                partner = PARTNERS[kana][0]
                cons_ref = {"bank_path": source_bank, "unit_id": source_units[kana]}
                vowel_ref = {"bank_path": source_bank, "unit_id": source_units[partner]}
                params_a = {"kana": kana, "cons": cons_ref, "vowel": vowel_ref,
                            "crossfade_ms": 20, "mode": "alchemy"}
                params_b = dict(params_a, mode="simple")
                res_a = alchemy.synthesize(conn, params_a)
                res_b = alchemy.synthesize(conn, params_b)
                # Genuine target from the real bank (same 44.1 kHz mono).
                genuine = read_float44(real_bank.replace(".nama-voices.json", ".wav"),
                                       res_a_unit_start(real_units[kana]),
                                       res_a_unit_end(real_units[kana]))
                dist_a = log_spectral_distance(res_a["samples"], genuine)
                dist_b = log_spectral_distance(res_b["samples"], genuine)
                rows_a.append(dist_a)
                rows_b.append(dist_b)
                print(f"  {kana}: stageA={dist_a:.4f}  simple={dist_b:.4f}  "
                      f"gain={res_a['join']['gain']:.3f}")
            avg_a = sum(rows_a) / len(rows_a)
            avg_b = sum(rows_b) / len(rows_b)
            print(f"  average: stageA={avg_a:.4f}  simple={avg_b:.4f}  "
                  f"({sum(1 for a, b in zip(rows_a, rows_b) if a < b)}/{len(rows_a)} better)")
            check(len(rows_a) >= 10, "fewer than 10 comparison examples")
            check(avg_a <= avg_b, f"stage A average worse than simple: {avg_a} > {avg_b}")
        finally:
            conn.close()

        print(f"join max step: {join_max:.6f} (whole clip max {whole_max:.6f})")
        print("PASS")
        return 0
    finally:
        side.close()
        shutil.rmtree(tmp, ignore_errors=True)


def res_a_unit_start(unit):
    return float(unit["start"])


def res_a_unit_end(unit):
    return float(unit["end"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print(f"FAIL: {exc}")
        sys.exit(1)
