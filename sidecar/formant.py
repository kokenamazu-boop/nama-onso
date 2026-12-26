"""Voice brightness from vowel formants (numpy + standard library only).

The brightness of a vowel is the geometric mean of its first three formants
(F1..F3) in Hz, estimated with LPC on the middle of the vowel segment.

Public API:
    vowel_segment(unit)          -> (start, end) seconds or None
    measure(path, start, end)    -> Hz (float) or None
    analyze_unit(path, unit)     -> Hz (float) or None

``None`` means unvoiced, too short, or not enough formant peaks were found.
The source WAV is only read.
"""
from __future__ import annotations

import math
import wave
from typing import Optional, Tuple

try:
    import numpy as np
except Exception:  # pragma: no cover - numpy is a runtime dependency
    np = None

VOWELS = set("aiueo")
MIN_VOWEL_SECONDS = 0.040
EDGE_TRIM = 0.20            # analyse the central 60% of the vowel segment
FRAME_SECONDS = 0.025
HOP_SECONDS = 0.010
MIN_ANALYSIS_SECONDS = 0.015
TARGET_RATE = 16000.0


def vowel_segment(unit: dict) -> Optional[Tuple[float, float]]:
    """Absolute (start, end) of the vowel in a bank unit.

    Uses ``phoneme_starts`` when it matches ``phonemes``; otherwise falls back
    to the latter half of the unit range.
    """
    try:
        start = float(unit.get("start"))
        end = float(unit.get("end"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(start) and math.isfinite(end)) or end <= start:
        return None
    phonemes = [str(p) for p in str(unit.get("phonemes") or "").split() if p]
    starts = []
    for value in unit.get("phoneme_starts") or []:
        try:
            starts.append(float(value))
        except (TypeError, ValueError):
            starts = []
            break
    if phonemes and len(starts) == len(phonemes):
        index = -1
        for i, p in enumerate(phonemes):
            if p in VOWELS:
                index = i
        if index >= 0:
            a = starts[index]
            b = starts[index + 1] if index + 1 < len(starts) else end
            a = max(start, min(end, a))
            b = max(start, min(end, b))
            if b > a:
                return (a, b)
    mid = (start + end) / 2.0
    return (mid, end)


def _decode(raw: bytes, width: int, channels: int):
    if width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    elif width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, dtype=np.uint8)
        if b.size % 3:
            b = b[: b.size - (b.size % 3)]
        b = b.reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - (1 << 24), v)
        data = v.astype(np.float64) / 8388608.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
    else:
        raise ValueError(f"unsupported sample width {width}")
    if channels > 1:
        n = (data.size // channels) * channels
        data = data[:n].reshape(-1, channels).mean(axis=1)
    return data


def _lowpass(sig, cutoff_ratio: float, taps: int):
    n = np.arange(taps) - (taps - 1) / 2.0
    h = 2.0 * cutoff_ratio * np.sinc(2.0 * cutoff_ratio * n)
    h *= np.hamming(taps)
    total = h.sum()
    if total:
        h /= total
    return np.convolve(sig, h, mode="same")


def _decimate(sig, sr: int):
    factor = max(1, int(round(sr / TARGET_RATE)))
    if factor <= 1:
        return sig, float(sr)
    # Low-pass before dropping samples so high frequencies do not alias into
    # the formant band.
    cutoff = 0.45 / factor
    filtered = _lowpass(sig, cutoff, max(11, 8 * factor + 1))
    return filtered[::factor], sr / float(factor)


def _voiced(sig, fs: float) -> bool:
    n = sig.size
    if n < 32:
        return False
    rms = float(np.sqrt(np.mean(sig * sig)))
    if rms < 1e-4:
        return False
    x = sig - float(np.mean(sig))
    power = float(np.dot(x, x))
    if power <= 1e-12:
        return False
    size = 1
    while size < 2 * n:
        size *= 2
    spec = np.fft.rfft(x, size)
    ac = np.fft.irfft(spec * np.conj(spec), size)[:n]
    ac = ac / ac[0]
    lag_min = max(1, int(fs / 1500.0))
    lag_max = min(n - 2, int(fs / 60.0))
    if lag_max <= lag_min:
        return False
    return float(np.max(ac[lag_min:lag_max + 1])) >= 0.35


def _lpc(frame, order: int):
    n = frame.size
    if n <= order:
        return None
    r = np.empty(order + 1, dtype=np.float64)
    for k in range(order + 1):
        r[k] = float(np.dot(frame[: n - k], frame[k:]))
    if r[0] <= 0.0:
        return None
    a = np.zeros(order + 1, dtype=np.float64)
    a[0] = 1.0
    err = r[0]
    for i in range(1, order + 1):
        acc = r[i] + float(np.dot(a[1:i], r[i - 1:0:-1]))
        k = -acc / err
        prev = a.copy()
        for j in range(1, i):
            a[j] = prev[j] + k * prev[i - j]
        a[i] = k
        err *= (1.0 - k * k)
        if err <= 1e-12:
            break
    return a


def _formants(frame, fs: float, order: int) -> Optional[Tuple[float, float, float]]:
    frame = frame - float(np.mean(frame))
    if frame.size < 8 or float(np.dot(frame, frame)) <= 1e-12:
        return None
    pre = np.empty_like(frame)
    pre[0] = frame[0]
    pre[1:] = frame[1:] - 0.97 * frame[:-1]
    windowed = pre * np.hamming(pre.size)
    a = _lpc(windowed, order)
    if a is None:
        return None
    try:
        roots = np.roots(a)
    except Exception:  # noqa: BLE001 - bad polynomial just skips the frame
        return None
    peaks = []
    nyquist = fs / 2.0

    def find(limit: float):
        found = []
        for root in roots:
            if root.imag <= 1e-6:
                continue
            freq = math.atan2(root.imag, root.real) * fs / (2.0 * math.pi)
            mag = abs(root)
            if mag <= 1e-9:
                continue
            bw = -math.log(mag) * fs / math.pi
            if 120.0 <= freq <= min(4500.0, nyquist * 0.9) and 2.0 <= bw <= limit:
                found.append(freq)
        found.sort()
        return found

    # Prefer ordinary formant bandwidths; high-pitched voices can leave one
    # formant as a broad pole, so retry with a wider limit before giving up.
    for limit in (600.0, 1300.0):
        peaks = find(limit)
        if len(peaks) >= 3:
            break
    if len(peaks) < 3:
        return None
    f1, f2, f3 = peaks[0], peaks[1], peaks[2]
    if not (150.0 <= f1 <= 1300.0 and 400.0 <= f2 <= 3300.0
            and 1000.0 <= f3 <= 4300.0):
        return None
    if not (f1 < f2 < f3):
        return None
    return (f1, f2, f3)


def measure(path: str, start: float, end: float) -> Optional[float]:
    """Brightness (geometric mean of F1..F3 in Hz) for one WAV segment."""
    if np is None:
        return None
    if not (math.isfinite(start) and math.isfinite(end)) or end <= start:
        return None
    if end - start < MIN_VOWEL_SECONDS:
        return None
    try:
        with wave.open(path, "rb") as w:
            sr = w.getframerate()
            channels = w.getnchannels()
            width = w.getsampwidth()
            total = w.getnframes()
            if sr <= 0 or channels <= 0:
                return None
            a = max(0, int(round(start * sr)))
            b = min(total, int(round(end * sr)))
            if b - a < int(sr * MIN_VOWEL_SECONDS):
                return None
            w.setpos(a)
            raw = w.readframes(b - a)
        sig = _decode(raw, width, channels)
    except Exception:  # noqa: BLE001 - unreadable/odd WAV -> unmeasurable
        return None
    if sig.size < int(sr * MIN_VOWEL_SECONDS):
        return None
    lo = int(sig.size * EDGE_TRIM)
    hi = int(sig.size * (1.0 - EDGE_TRIM))
    if hi <= lo:
        return None
    central = sig[lo:hi]
    central, fs = _decimate(central, sr)
    if fs <= 0 or central.size < int(fs * MIN_ANALYSIS_SECONDS):
        return None
    if not _voiced(central, fs):
        return None
    # 10 poles cover three formants plus the spectral tilt without fitting
    # individual harmonics of a high-pitched voice.
    order = 10
    frame_len = max(int(fs * MIN_ANALYSIS_SECONDS), int(round(fs * FRAME_SECONDS)))
    frame_len = min(frame_len, central.size)
    hop = max(1, int(round(fs * HOP_SECONDS)))
    if frame_len < 8:
        return None
    frames = []
    pos = 0
    while pos + frame_len <= central.size:
        frame = central[pos:pos + frame_len]
        if float(np.sqrt(np.mean(frame * frame))) >= 1e-4:
            found = _formants(frame, fs, order)
            if found is not None:
                frames.append(found)
        pos += hop
    if not frames:
        # Short central part: try the whole central slice as one frame.
        if central.size >= 8:
            found = _formants(central, fs, order)
            if found is not None:
                frames.append(found)
    if not frames:
        return None
    f1 = float(np.median([f[0] for f in frames]))
    f2 = float(np.median([f[1] for f in frames]))
    f3 = float(np.median([f[2] for f in frames]))
    if min(f1, f2, f3) <= 0:
        return None
    value = (f1 * f2 * f3) ** (1.0 / 3.0)
    if not math.isfinite(value):
        return None
    return round(value, 1)


def analyze_unit(path: str, unit: dict) -> Optional[float]:
    segment = vowel_segment(unit)
    if segment is None:
        return None
    return measure(path, segment[0], segment[1])
