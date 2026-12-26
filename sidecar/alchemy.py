"""Phoneme alchemy: pick consonant/vowel candidates and join them.

The feature builds a sound that is not in the library by cutting a consonant
from one candidate and a vowel from another candidate of the user's own
material. No generated speech, no voice conversion, no pitch or formant
shaping: only cuts and crossfades of existing samples.

Quality steps (stage A of ``tasks/20261228-alchemy-research.md``):

1. consonants keep their phoneme symbol (sh/ch/ts/f/ky ... are separate) and a
   consonant candidate with the same following vowel is preferred;
2. when that vowel matches, the consonant side is used through the vowel onset
   and the join is made in the vowel steady part;
3. the cut point is searched within +/-30 ms for the smallest spectral
   mismatch;
4. voiced joins are period-aligned by waveform correlation before crossfading;
5. the crossfade length depends on the consonant kind (plosives keep their
   burst short, fricatives and nasals are longer).

All functions only read the source WAVs. Every new WAV is 44.1 kHz / 24-bit /
mono, written through ``export_audio.convert``.
"""
from __future__ import annotations

import hashlib
import math
import os
import statistics
import tempfile
import wave
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

import core  # noqa: E402
import db  # noqa: E402
import export_audio  # noqa: E402
import formant  # noqa: E402

EXPORT_RATE = export_audio.EXPORT_SAMPLE_RATE
VOWELS = set("aiueo")
DEFAULT_CROSSFADE_MS = 20.0
MIN_CROSSFADE_MS = 5.0
MAX_CROSSFADE_MS = 60.0
STEADY_SECONDS = 0.030          # vowel steady part kept from a same-vowel consonant
SEARCH_WINDOW_SECONDS = 0.030   # +/- cut search (stage A3)
SEARCH_STEP_SECONDS = 0.002     # 2 ms steps
SPECTRAL_WINDOW_SECONDS = 0.020
PREVIEW_DIR = os.path.join(tempfile.gettempdir(), "nama_phoneme_preview")

PLOSIVES = {"k", "g", "t", "d", "p", "b", "ky", "gy", "ty", "dy", "py", "by"}
FRICATIVES = {"s", "sh", "z", "j", "ts", "ch", "h", "f", "hy", "sy", "zy"}
NASALS = {"m", "n", "N", "my", "ny"}
SEMIVOWELS = {"y", "w", "r", "ry"}

ROW_KEYS = ("bank_path", "unit_id", "name", "phonemes", "start", "end", "midi", "hz",
            "strength", "checked", "source", "lyrics", "cons", "vowel", "prev_vowel",
            "next_cons", "raw_name", "favorite", "hidden", "tags", "song")

ROW_SQL = (
    "SELECT u.bank_path, u.unit_id, COALESCE(a.name, u.name), u.phonemes, u.start, u.end,"
    " u.midi, u.hz, u.strength, u.checked, b.source, b.lyrics, u.cons, u.vowel,"
    " u.prev_vowel, u.next_cons, u.name,"
    " COALESCE(f.favorite, 0), COALESCE(f.hidden, 0), COALESCE(f.tags, ''),"
    " COALESCE(b.song, '')"
    " FROM units u JOIN banks b ON b.path = u.bank_path"
    " LEFT JOIN aliases a ON a.bank_path = u.bank_path AND a.unit_id = u.unit_id"
    " LEFT JOIN unit_flags f ON f.bank_path = u.bank_path AND f.unit_id = u.unit_id"
)


# ------------------------------------------------------------------ helpers
def log(*parts: Any) -> None:
    import sys
    print(*parts, file=sys.stderr, flush=True)


def _ref(value: Any) -> Dict[str, str]:
    if not isinstance(value, dict):
        return {"bank_path": "", "unit_id": ""}
    return {
        "bank_path": str(value.get("bank_path") or value.get("bankPath") or ""),
        "unit_id": str(value.get("unit_id") or value.get("unitId") or ""),
    }


def _kana_from(params: Dict[str, Any]) -> str:
    return str(params.get("kana") or params.get("text") or params.get("mora") or "")


def _crossfade_ms(value: Any) -> float:
    if value is None or value == "":
        return DEFAULT_CROSSFADE_MS
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("クロスフェード長が数値ではありません。")
    if not math.isfinite(number):
        raise ValueError("クロスフェード長が数値ではありません。")
    if number < MIN_CROSSFADE_MS or number > MAX_CROSSFADE_MS:
        raise ValueError(
            f"クロスフェード長は {MIN_CROSSFADE_MS:.0f}〜{MAX_CROSSFADE_MS:.0f}ms で指定してください。")
    return number


def _mode(params: Dict[str, Any]) -> str:
    mode = str(params.get("mode") or "alchemy").strip().lower()
    if mode in ("stage_a", "stage-a", "a", "alchemy", "full"):
        return "alchemy"
    if mode in ("simple", "crossfade", "baseline"):
        return "simple"
    raise ValueError(f"合成モードが不明です: {mode}")


def parse_kana(text: str) -> Tuple[str, str, str, List[str]]:
    """Validate one consonant+vowel mora and return (mora, cons, vowel, phonemes)."""
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("かなを入力してください。")
    mora_list = core.split_mora(raw)
    if len(mora_list) != 1:
        raise ValueError(f"1モーラの かな を入力してください: {raw}")
    mora = mora_list[0]
    cons = core.kana_cons(mora)
    vowel = core.kana_vowel(mora)
    if not cons or not vowel or cons in ("cl", "N"):
        raise ValueError(f"子音＋母音の1モーラではありません（対象外）: {raw}")
    return mora, cons, vowel, [cons, vowel]


def consonant_kind(cons: str) -> Tuple[str, float]:
    """Return (kind, crossfade scale) for stage A5."""
    text = str(cons or "").strip()
    if text in PLOSIVES:
        return "plosive", 0.5
    if text in FRICATIVES:
        return "fricative", 1.3
    if text in NASALS:
        return "nasal", 1.4
    if text in SEMIVOWELS:
        return "semivowel", 1.2
    return "other", 1.0


def _steady_offset(vowel_start: float, vowel_end: float) -> float:
    span = max(0.0, float(vowel_end) - float(vowel_start))
    return min(STEADY_SECONDS, span * 0.25)


def _bank_units(bank_path: str, cache: Dict[str, Dict[str, dict]]) -> Dict[str, dict]:
    if bank_path not in cache:
        mapping: Dict[str, dict] = {}
        try:
            bank = core.load_voicebank(bank_path)
            for index, item in enumerate(bank.get("units") or []):
                uid = str(item.get("id") or "")
                if uid not in mapping:
                    mapping[uid] = item
                mapping.setdefault(f"index:{index}", item)
        except Exception as exc:  # noqa: BLE001 - bad JSON is handled by the caller
            log("alchemy bank read failed:", os.path.basename(bank_path), repr(exc))
        cache[bank_path] = mapping
    return cache[bank_path]


def _unit_for(row: dict, cache: Dict[str, Dict[str, dict]]) -> Optional[dict]:
    units = _bank_units(row["bank_path"], cache)
    unit = units.get(str(row.get("unit_id") or ""))
    if unit is None:
        return None
    return unit


def _fetch_row(conn, ref: Dict[str, str]) -> dict:
    bank_path = str(ref.get("bank_path") or "")
    unit_id = str(ref.get("unit_id") or "")
    if not bank_path or not unit_id:
        raise ValueError("候補（bank_path / unit_id）を指定してください。")
    row = conn.execute(ROW_SQL + " WHERE u.bank_path = ? AND u.unit_id = ?",
                       (bank_path, unit_id)).fetchone()
    if row is None:
        raise ValueError("候補が見つかりません。")
    out = dict(zip(ROW_KEYS, row))
    out["display"] = core.display_name(out["name"], out["phonemes"])
    return out


def _phoneme_starts(unit: dict) -> Optional[Tuple[List[str], List[float]]]:
    phonemes = [str(p) for p in str(unit.get("phonemes") or "").split() if p]
    raw = unit.get("phoneme_starts") or []
    try:
        starts = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if not phonemes or len(starts) != len(phonemes):
        return None
    return phonemes, starts


def consonant_bounds(unit: Optional[dict]) -> Optional[Dict[str, Any]]:
    """Consonant/vowel split from ``phoneme_starts``; None when unusable."""
    if not unit:
        return None
    info = _phoneme_starts(unit)
    if info is None:
        return None
    phonemes, starts = info
    vowel_index = -1
    for index, phoneme in enumerate(phonemes):
        if phoneme in VOWELS:
            vowel_index = index
    if vowel_index <= 0:
        return None
    try:
        start = float(unit.get("start"))
        end = float(unit.get("end"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(start) and math.isfinite(end)) or end <= start:
        return None
    vowel_start = starts[vowel_index]
    vowel_end = starts[vowel_index + 1] if vowel_index + 1 < len(starts) else end
    if not (start < vowel_start < vowel_end <= end + 1e-6):
        return None
    return {
        "start": start,
        "vowel_start": vowel_start,
        "vowel_end": vowel_end,
        "end": end,
        "vowel": phonemes[vowel_index],
        "cons": " ".join(phonemes[:vowel_index]),
    }


def vowel_bounds(unit: Optional[dict]) -> Optional[Tuple[float, float]]:
    if not unit:
        return None
    segment = formant.vowel_segment(unit)
    if segment is None:
        return None
    try:
        start = float(unit.get("start"))
        end = float(unit.get("end"))
    except (TypeError, ValueError):
        return None
    v_start = max(start, min(end, float(segment[0])))
    v_end = max(start, min(end, float(segment[1])))
    if v_end - v_start < 0.010:
        return None
    return v_start, v_end


def _brightness(conn, row: dict, unit: Optional[dict], cache: Dict[Tuple, Optional[float]]) -> Optional[float]:
    if unit is None:
        unit = {"start": row.get("start"), "end": row.get("end"),
                "phonemes": row.get("phonemes"), "phoneme_starts": []}
    segment = formant.vowel_segment(unit)
    source = str(row.get("source") or "")
    if segment is None:
        return None
    seg_start, seg_end = float(segment[0]), float(segment[1])
    key = (source, round(seg_start, 6), round(seg_end, 6))
    if key in cache:
        return cache[key]
    value: Optional[float] = None
    if conn is not None:
        try:
            found = conn.execute(
                "SELECT bright, source, seg_start, seg_end FROM unit_brightness"
                " WHERE bank_path = ? AND unit_id = ?",
                (row["bank_path"], row["unit_id"])).fetchone()
            if (found is not None and str(found[1] or "") == source
                    and abs(float(found[2]) - seg_start) < 1e-6
                    and abs(float(found[3]) - seg_end) < 1e-6):
                value = None if found[0] is None else float(found[0])
                cache[key] = value
                return value
        except Exception:  # noqa: BLE001 - table may not exist yet
            pass
    if source and os.path.isfile(source):
        try:
            value = formant.measure(source, seg_start, seg_end)
        except Exception:  # noqa: BLE001 - unmeasurable stays None
            value = None
    cache[key] = value
    return value


def _candidate(row: dict, bright: Optional[float]) -> Dict[str, Any]:
    midi = row.get("midi")
    start = float(row.get("start") or 0.0)
    end = float(row.get("end") or 0.0)
    return {
        "bank_path": row["bank_path"],
        "unit_id": row["unit_id"],
        "name": row.get("name") or "",
        "display": row.get("display") or core.display_name(row.get("name") or "", row.get("phonemes") or ""),
        "phonemes": row.get("phonemes") or "",
        "cons": row.get("cons") or "",
        "vowel": row.get("vowel") or "",
        "midi": None if midi is None else float(midi),
        "note": db.midi_label(midi),
        "hz": row.get("hz"),
        "bright": bright,
        "ms": round((end - start) * 1000.0, 1),
        "start": start,
        "end": end,
        "favorite": bool(row.get("favorite")),
        "tags": row.get("tags") or "",
        "song": row.get("song") or "",
    }


def _distance(value: Any, reference: Any) -> float:
    if value is None or reference is None:
        return float("inf")
    try:
        return abs(float(value) - float(reference))
    except (TypeError, ValueError):
        return float("inf")


def _sort_candidates(rows: List[dict], ref_midi: Any, ref_bright: Any,
                     target_vowel: str) -> List[dict]:
    def key(row: dict):
        favor = 0 if row.get("favorite") else 1
        pitch = _distance(row.get("midi"), ref_midi)
        bright = _distance(row.get("bright"), ref_bright)
        # Research A1: same following vowel is the tie-breaker when the
        # requested keys (favourite, pitch, brightness) are equal.
        vowel_match = 0 if target_vowel and row.get("vowel") == target_vowel else 1
        return (favor, pitch, bright, vowel_match, row.get("display") or "", row.get("unit_id") or "")

    return sorted(rows, key=key)


def _anchor(rows: List[dict]) -> Optional[dict]:
    if not rows:
        return None
    midis = [float(r["midi"]) for r in rows if r.get("midi") is not None]
    median = statistics.median(midis) if midis else None

    def key(row: dict):
        favor = 0 if row.get("favorite") else 1
        midi = row.get("midi")
        pitch = abs(float(midi) - median) if (midi is not None and median is not None) else float("inf")
        return (favor, pitch, row.get("display") or "", row.get("unit_id") or "")

    return min(rows, key=key)


def _find_ref(rows: List[dict], ref: Dict[str, str]) -> Optional[dict]:
    if not ref.get("bank_path") or not ref.get("unit_id"):
        return None
    for row in rows:
        if row["bank_path"] == ref["bank_path"] and row["unit_id"] == ref["unit_id"]:
            return row
    return None


# --------------------------------------------------------------- candidates
def candidates(conn, params: Dict[str, Any]) -> Dict[str, Any]:
    if conn is None:
        raise RuntimeError("索引が開かれていません。")
    mora, cons, vowel, phonemes = parse_kana(_kana_from(params))
    bank_cache: Dict[str, Dict[str, dict]] = {}
    bright_cache: Dict[Tuple, Optional[float]] = {}

    cons_rows: List[dict] = []
    for row in db.search(conn, cons=cons, exact=True, hidden=None, sort="name"):
        if str(row.get("cons") or "").strip() != cons:
            continue
        unit = _unit_for(row, bank_cache)
        if consonant_bounds(unit) is None:
            continue  # no phoneme_starts -> never used on the consonant side
        cons_rows.append(_candidate(row, _brightness(conn, row, unit, bright_cache)))

    vowel_rows: List[dict] = []
    for row in db.search(conn, vowel=vowel, exact=True, hidden=None, sort="name"):
        if str(row.get("vowel") or "").strip() != vowel:
            continue
        unit = _unit_for(row, bank_cache)
        if vowel_bounds(unit) is None:
            continue
        vowel_rows.append(_candidate(row, _brightness(conn, row, unit, bright_cache)))

    cons_ref = _ref(params.get("cons_ref") or params.get("selected_cons"))
    vowel_ref = _ref(params.get("vowel_ref") or params.get("selected_vowel"))
    cons_anchor = _find_ref(cons_rows, cons_ref) or _anchor(cons_rows)
    vowel_anchor = _find_ref(vowel_rows, vowel_ref) or _anchor(vowel_rows)

    cons_sorted = _sort_candidates(
        cons_rows,
        vowel_anchor.get("midi") if vowel_anchor else None,
        vowel_anchor.get("bright") if vowel_anchor else None,
        vowel,
    )
    vowel_sorted = _sort_candidates(
        vowel_rows,
        cons_anchor.get("midi") if cons_anchor else None,
        cons_anchor.get("bright") if cons_anchor else None,
        vowel,
    )
    message = ""
    if not cons_sorted:
        message = f"子音「{cons}」の候補が素材にありません。"
    return {
        "kana": mora,
        "cons": cons,
        "vowel": vowel,
        "phonemes": phonemes,
        "cons_candidates": cons_sorted,
        "vowel_candidates": vowel_sorted,
        "cons_empty": not cons_sorted,
        "message": message,
    }


# --------------------------------------------------------------- synthesis
def _read_mono(path: str, t0: float, t1: float) -> np.ndarray:
    """Read [t0, t1) as mono float samples at 44.1 kHz."""
    samples, sr = export_audio.read_clip(path, t0, t1)
    arr = np.asarray(samples, dtype=np.float64)
    if arr.size == 0:
        return arr
    if sr != EXPORT_RATE:
        if getattr(export_audio, "np", None) is not None:
            arr = np.asarray(export_audio._resample_np(arr, sr), dtype=np.float64)
        else:
            arr = np.asarray(export_audio._resample_py(arr.tolist(), sr), dtype=np.float64)
    return arr


def _idx(seconds: float, origin: float, length: int) -> int:
    value = int(round((float(seconds) - float(origin)) * EXPORT_RATE))
    return max(0, min(int(length), value))


def _log_spectrum(samples: np.ndarray) -> np.ndarray:
    if samples.size < 8:
        return np.zeros(1, dtype=np.float64)
    x = samples - float(np.mean(samples))
    window = np.hanning(x.size)
    spec = np.abs(np.fft.rfft(x * window))
    freqs = np.fft.rfftfreq(x.size, d=1.0 / EXPORT_RATE)
    mag = np.log(spec + 1e-9)
    # Focus on the audible/formant band; ignore exact DC.
    mask = (freqs >= 60.0) & (freqs <= min(8000.0, EXPORT_RATE / 2.0))
    if not np.any(mask):
        mask = np.ones_like(freqs, dtype=bool)
        mask[0] = False
    selected = mag[mask]
    return selected - float(np.mean(selected))


def _spectral_diff(a: np.ndarray, b: np.ndarray) -> float:
    if a.size < 8 or b.size < 8:
        return float("inf")
    n = min(a.size, b.size)
    sa = _log_spectrum(a[:n])
    sb = _log_spectrum(b[:n])
    if sa.size != sb.size:
        return float("inf")
    return float(np.sqrt(np.mean((sa - sb) ** 2)))


def _periodic_strength(signal: np.ndarray) -> Tuple[float, int]:
    """Autocorrelation peak strength and its lag (samples)."""
    n = int(signal.size)
    if n < 64:
        return 0.0, 0
    x = signal - float(np.mean(signal))
    power = float(np.dot(x, x))
    if power <= 1e-12:
        return 0.0, 0
    ac = np.correlate(x, x, mode="full")[n - 1:]
    ac = ac / (ac[0] + 1e-12)
    lag_min = max(1, int(EXPORT_RATE / 1000.0))
    lag_max = min(n // 2, int(EXPORT_RATE / 60.0))
    if lag_max <= lag_min:
        return 0.0, 0
    segment = ac[lag_min:lag_max + 1]
    idx = int(np.argmax(segment))
    return float(segment[idx]), int(lag_min + idx)


def _best_lag(ref: np.ndarray, pool: np.ndarray, center: int, max_shift: int,
              min_index: int) -> Tuple[int, float]:
    n = int(ref.size)
    ref_centered = ref - float(np.mean(ref))
    ref_norm = float(np.linalg.norm(ref_centered))
    if ref_norm <= 1e-12:
        return 0, 0.0
    best_lag = 0
    best_corr = -2.0
    for lag in range(-max_shift, max_shift + 1):
        start = center + lag
        if start < min_index or start + n > pool.size:
            continue
        segment = pool[start:start + n]
        seg_centered = segment - float(np.mean(segment))
        seg_norm = float(np.linalg.norm(seg_centered))
        if seg_norm <= 1e-12:
            continue
        corr = float(np.dot(ref_centered, seg_centered) / (ref_norm * seg_norm))
        if corr > best_corr + 1e-9 or (abs(corr - best_corr) <= 1e-9 and abs(lag) < abs(best_lag)):
            best_corr = corr
            best_lag = lag
    return best_lag, best_corr


def _mix_crossfade(cons: np.ndarray, vowel: np.ndarray, xf: int, linear: bool) -> np.ndarray:
    lc = int(cons.size)
    lv = int(vowel.size)
    if xf <= 0 or lc <= 0 or lv <= 0:
        raise ValueError("音声が短すぎて合成できません。")
    out = np.zeros(lc + lv - xf, dtype=np.float64)
    if lc - xf > 0:
        out[:lc - xf] = cons[:lc - xf]
    if xf == 1:
        fade_out = np.array([1.0])
        fade_in = np.array([1.0])
    else:
        t = np.linspace(0.0, 1.0, xf)
        if linear:
            fade_out = 1.0 - t
            fade_in = t
        else:
            fade_out = np.cos(t * math.pi / 2.0)
            fade_in = np.sin(t * math.pi / 2.0)
    out[lc - xf:lc] = cons[lc - xf:] * fade_out + vowel[:xf] * fade_in
    if lv > xf:
        out[lc:] = vowel[xf:]
    return out


def _prepare(conn, params: Dict[str, Any]) -> Dict[str, Any]:
    mora, cons, vowel, phonemes = parse_kana(_kana_from(params))
    cons_ref = _ref(params.get("cons") or params.get("cons_ref") or params.get("consonant"))
    vowel_ref = _ref(params.get("vowel") or params.get("vowel_ref") or params.get("vowel_side"))
    cons_row = _fetch_row(conn, cons_ref)
    vowel_row = _fetch_row(conn, vowel_ref)
    if str(cons_row.get("cons") or "").strip() != cons:
        raise ValueError(f"子音側の候補が「{cons}」ではありません。")
    if str(vowel_row.get("vowel") or "").strip() != vowel:
        raise ValueError(f"母音側の候補が「{vowel}」ではありません。")
    bank_cache: Dict[str, Dict[str, dict]] = {}
    cons_unit = _unit_for(cons_row, bank_cache)
    vowel_unit = _unit_for(vowel_row, bank_cache)
    if cons_unit is None:
        raise ValueError("子音側の素材集から候補を読めませんでした。")
    if vowel_unit is None:
        raise ValueError("母音側の素材集から候補を読めませんでした。")
    if not cons_row.get("source") or not os.path.isfile(str(cons_row["source"])):
        raise ValueError("子音側の元WAVが見つかりません。")
    if not vowel_row.get("source") or not os.path.isfile(str(vowel_row["source"])):
        raise ValueError("母音側の元WAVが見つかりません。")
    c_bounds = consonant_bounds(cons_unit)
    if c_bounds is None:
        raise ValueError("子音側の候補に phoneme_starts がありません（子音側には使えません）。")
    v_bounds = vowel_bounds(vowel_unit)
    if v_bounds is None:
        raise ValueError("母音側の候補の母音区間を取れませんでした。")
    return {
        "mora": mora, "cons": cons, "vowel": vowel, "phonemes": phonemes,
        "cons_row": cons_row, "vowel_row": vowel_row,
        "cons_unit": cons_unit, "vowel_unit": vowel_unit,
        "c_bounds": c_bounds, "v_bounds": v_bounds,
    }


def _synthesize_prepared(prep: Dict[str, Any], requested_ms: float, mode: str) -> Dict[str, Any]:
    cons_row = prep["cons_row"]
    vowel_row = prep["vowel_row"]
    cons_unit = prep["cons_unit"]
    vowel_unit = prep["vowel_unit"]
    c_bounds = prep["c_bounds"]
    v_bounds = prep["v_bounds"]
    target_vowel = prep["vowel"]

    cons_arr = _read_mono(str(cons_row["source"]), c_bounds["start"], c_bounds["end"])
    vowel_arr = _read_mono(str(vowel_row["source"]), float(vowel_unit["start"]), float(vowel_unit["end"]))
    if cons_arr.size == 0:
        raise ValueError("子音側の音声を読めませんでした。")
    if vowel_arr.size == 0:
        raise ValueError("母音側の音声を読めませんでした。")
    c_origin = c_bounds["start"]
    v_origin = float(vowel_unit["start"])

    same_vowel = (mode != "simple") and (c_bounds["vowel"] == target_vowel)
    cons_steady = _steady_offset(c_bounds["vowel_start"], c_bounds["vowel_end"]) if same_vowel else 0.0
    vowel_steady = _steady_offset(v_bounds[0], v_bounds[1]) if same_vowel else 0.0
    nominal_cons_end = c_bounds["vowel_start"] + cons_steady
    nominal_vowel_start = v_bounds[0] + vowel_steady

    kind, scale = consonant_kind(prep["cons"])
    if mode == "simple":
        effective_ms = requested_ms
    else:
        effective_ms = min(MAX_CROSSFADE_MS, max(MIN_CROSSFADE_MS, requested_ms * scale))

    # Make sure both clips are long enough for the requested crossfade.
    max_cons = max(0.0, nominal_cons_end + SEARCH_WINDOW_SECONDS - c_bounds["start"])
    max_vowel = max(0.0, v_bounds[1] - (nominal_vowel_start - SEARCH_WINDOW_SECONDS))
    xf_seconds = min(effective_ms / 1000.0, max_cons, max_vowel)
    if xf_seconds < 1.0 / EXPORT_RATE:
        raise ValueError("音声が短すぎてクロスフェードできません。")

    def clamp_points(cons_end: float, vowel_start: float) -> Tuple[float, float]:
        min_end = c_bounds["start"] + xf_seconds
        cons_end = max(min_end, min(c_bounds["end"], cons_end))
        max_start = v_bounds[1] - xf_seconds
        vowel_start = max(v_bounds[0], min(max_start, vowel_start))
        return cons_end, vowel_start

    cons_start_idx = _idx(c_bounds["start"], c_origin, cons_arr.size)
    v_start_idx = _idx(v_bounds[0], v_origin, vowel_arr.size)
    v_end_idx = _idx(v_bounds[1], v_origin, vowel_arr.size)

    chosen_delta = 0.0
    best_diff = float("inf")
    if mode == "simple":
        deltas = [0.0]
    else:
        steps = int(round(SEARCH_WINDOW_SECONDS / SEARCH_STEP_SECONDS))
        deltas = [index * SEARCH_STEP_SECONDS for index in range(-steps, steps + 1)]

    win_n = max(int(round(xf_seconds * EXPORT_RATE)),
                int(round(SPECTRAL_WINDOW_SECONDS * EXPORT_RATE)))
    selected = None
    for delta in deltas:
        cons_end, vowel_start = clamp_points(nominal_cons_end + delta, nominal_vowel_start + delta)
        e_idx = _idx(cons_end, c_origin, cons_arr.size)
        s_idx = _idx(vowel_start, v_origin, vowel_arr.size)
        if e_idx <= cons_start_idx + 1 or s_idx >= vowel_arr.size - 1:
            continue
        if e_idx - win_n < cons_start_idx or s_idx + win_n > vowel_arr.size:
            window = min(e_idx - cons_start_idx, vowel_arr.size - s_idx)
            if window < 16:
                continue
            local_window = window
        else:
            local_window = win_n
        diff = _spectral_diff(cons_arr[e_idx - local_window:e_idx],
                              vowel_arr[s_idx:s_idx + local_window])
        if selected is None or diff < best_diff - 1e-12:
            best_diff = diff
            selected = (delta, e_idx, s_idx)
            chosen_delta = delta
        if mode == "simple":
            break
    if selected is None:
        raise ValueError("切る位置が見つかりませんでした（音声が短すぎます）。")
    chosen_delta, cons_end_idx, vowel_start_idx = selected

    # Stage A4: period-align voiced joins by waveform correlation.
    period_used = False
    period_lag = 0
    period_corr = 0.0
    if mode != "simple":
        max_shift_guess = int(EXPORT_RATE / 120.0) + 4
        winsize = min(int(round(0.040 * EXPORT_RATE)),
                      cons_end_idx - cons_start_idx,
                      vowel_arr.size - vowel_start_idx - max_shift_guess)
        if winsize >= 128:
            ref = cons_arr[cons_end_idx - winsize:cons_end_idx]
            vhead = vowel_arr[vowel_start_idx:vowel_start_idx + winsize]
            ref_peak, period = _periodic_strength(ref)
            v_peak, _ = _periodic_strength(vhead)
            if ref_peak >= 0.35 and v_peak >= 0.35 and period > 1:
                max_shift = max(2, int(round(period / 2.0)))
                lag, corr = _best_lag(ref, vowel_arr, vowel_start_idx, max_shift, v_start_idx)
                if corr >= 0.30:
                    vowel_start_idx += lag
                    period_used = True
                    period_lag = lag
                    period_corr = corr

    # Extract pieces at 44.1 kHz.
    cons_piece = np.array(cons_arr[:cons_end_idx], dtype=np.float64, copy=True)
    vowel_piece = np.array(vowel_arr[vowel_start_idx:], dtype=np.float64, copy=True)
    if cons_piece.size == 0 or vowel_piece.size == 0:
        raise ValueError("切り出した音声が空です。")

    # Match the consonant side level to the vowel side by comparing the two
    # vowel segments, then apply that ratio to the whole consonant side. Using
    # the consonant piece itself would pull quiet consonants (k/t/s) up to the
    # vowel level.
    def _segment_rms(arr: np.ndarray, t0: float, t1: float, origin: float) -> float:
        a = _idx(t0, origin, arr.size)
        b = _idx(t1, origin, arr.size)
        if b - a < 2:
            return 0.0
        segment = arr[a:b]
        return float(np.sqrt(np.mean(segment * segment))) if segment.size else 0.0

    cons_vowel_rms = _segment_rms(cons_arr, c_bounds["vowel_start"], c_bounds["vowel_end"], c_origin)
    vowel_vowel_rms = _segment_rms(vowel_arr, v_bounds[0], v_bounds[1], v_origin)
    gain = 1.0
    if cons_vowel_rms > 1e-6 and vowel_vowel_rms > 1e-6:
        gain = float(min(20.0, max(0.05, vowel_vowel_rms / cons_vowel_rms)))
        cons_piece *= gain
        peak_cons = float(np.max(np.abs(cons_piece)))
        if peak_cons > 0.999:
            cons_piece *= 0.999 / peak_cons
            gain *= 0.999 / peak_cons

    xf_n = min(int(round(xf_seconds * EXPORT_RATE)), cons_piece.size, vowel_piece.size)
    min_xf_n = int(math.ceil(MIN_CROSSFADE_MS / 1000.0 * EXPORT_RATE))
    if xf_n < min_xf_n and cons_piece.size >= min_xf_n and vowel_piece.size >= min_xf_n:
        xf_n = min_xf_n
    if xf_n <= 0:
        raise ValueError("音声が短すぎてクロスフェードできません。")
    linear = bool(mode != "simple" and period_used and period_corr >= 0.30)
    out = _mix_crossfade(cons_piece, vowel_piece, xf_n, linear)

    normalization = 1.0
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.999:
        normalization = 0.999 / peak
        out *= normalization

    # Vowel start in the new clip (for phoneme_starts).
    if same_vowel:
        vowel_boundary = float(c_bounds["vowel_start"] - c_bounds["start"])
    else:
        vowel_boundary = float((cons_end_idx - xf_n) / EXPORT_RATE)
    duration = out.size / float(EXPORT_RATE)
    vowel_boundary = max(0.001, min(duration - 0.001, vowel_boundary))
    if duration <= 0.002:
        raise ValueError("合成結果が短すぎます。")

    join = {
        "mode": mode,
        "cons_kind": kind,
        "same_vowel": bool(same_vowel),
        "crossfade_ms": round(xf_n * 1000.0 / EXPORT_RATE, 2),
        "requested_crossfade_ms": requested_ms,
        "scale": scale,
        "cut_delta_ms": round(chosen_delta * 1000.0, 2),
        "spectral_diff": None if not math.isfinite(best_diff) else round(best_diff, 4),
        "period_aligned": bool(period_used),
        "period_lag_samples": int(period_lag),
        "period_corr": round(period_corr, 4),
        "linear_crossfade": bool(linear),
        "gain": round(gain, 4),
        "normalization": round(normalization, 4),
        "cons_end_seconds": round(c_origin + cons_end_idx / EXPORT_RATE, 6),
        "vowel_start_seconds": round(v_origin + vowel_start_idx / EXPORT_RATE, 6),
        "join_output_start": round(max(0.0, (cons_end_idx - xf_n) / EXPORT_RATE), 6),
        "join_output_end": round(cons_end_idx / EXPORT_RATE, 6),
    }
    return {
        "kana": prep["mora"],
        "phonemes": prep["phonemes"],
        "cons": prep["cons"],
        "vowel": prep["vowel"],
        "samples": out,
        "duration": round(duration, 6),
        "vowel_start": round(vowel_boundary, 6),
        "join": join,
        "cons_row": cons_row,
        "vowel_row": vowel_row,
    }


def _public_result(result: Dict[str, Any]) -> Dict[str, Any]:
    out = {key: value for key, value in result.items()
           if key not in ("samples", "cons_row", "vowel_row")}
    cons_row = result.get("cons_row") or {}
    vowel_row = result.get("vowel_row") or {}
    out["consonant"] = _row_record(cons_row)
    out["vowel_candidate"] = _row_record(vowel_row)
    return out


def _row_record(row: dict) -> Dict[str, Any]:
    return {
        "bank_path": row.get("bank_path") or "",
        "unit_id": row.get("unit_id") or "",
        "name": row.get("name") or "",
        "display": row.get("display") or "",
        "phonemes": row.get("phonemes") or "",
        "cons": row.get("cons") or "",
        "vowel": row.get("vowel") or "",
        "start": row.get("start"),
        "end": row.get("end"),
        "source": row.get("source") or "",
    }


def synthesize(conn, params: Dict[str, Any]) -> Dict[str, Any]:
    """Synthesize and return samples (kept for tests/evaluation; not an RPC)."""
    prep = _prepare(conn, params)
    requested_ms = _crossfade_ms(params.get("crossfade_ms", params.get("crossfade")))
    mode = _mode(params)
    result = _synthesize_prepared(prep, requested_ms, mode)
    out = {key: value for key, value in result.items()
           if key not in ("cons_row", "vowel_row")}
    out["consonant"] = _row_record(result.get("cons_row") or {})
    out["vowel_candidate"] = _row_record(result.get("vowel_row") or {})
    return out


# ---------------------------------------------------------- preview / save
def write_samples(path: str, samples: np.ndarray) -> None:
    """Write mono float samples as 44.1 kHz / 24-bit WAV."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    payload = export_audio.convert(samples, EXPORT_RATE)
    if not payload:
        raise ValueError("書き出す音声が空です。")
    with wave.open(path, "wb") as handle:
        handle.setnchannels(export_audio.EXPORT_CHANNELS)
        handle.setsampwidth(export_audio.EXPORT_BITS // 8)
        handle.setframerate(EXPORT_RATE)
        handle.writeframes(payload)


def preview(conn, params: Dict[str, Any]) -> Dict[str, Any]:
    prep = _prepare(conn, params)
    requested_ms = _crossfade_ms(params.get("crossfade_ms", params.get("crossfade")))
    mode = _mode(params)
    result = _synthesize_prepared(prep, requested_ms, mode)
    key_parts = [
        result["kana"], result["cons"], result["vowel"], mode, str(requested_ms),
        str(params.get("cons") or params.get("cons_ref") or ""),
        str(params.get("vowel") or params.get("vowel_ref") or ""),
    ]
    tag = hashlib.sha1("|".join(key_parts).encode("utf-8")).hexdigest()[:12]
    path = os.path.join(PREVIEW_DIR, f"alchemy_{tag}.wav")
    write_samples(path, result["samples"])
    out = _public_result(result)
    out["path"] = path
    return out


def _safe_name(text: str) -> str:
    bad = '\\/:*?"<>|\r\n\t'
    cleaned = "".join("_" if c in bad else c for c in text).strip()
    return cleaned or "alchemy"


def _unique_paths(folder: str, base: str) -> Tuple[str, str]:
    alchemy_dir = os.path.join(folder, "alchemy")
    os.makedirs(alchemy_dir, exist_ok=True)
    number = 1
    while True:
        suffix = "" if number == 1 else f"_{number}"
        wav_path = os.path.join(alchemy_dir, f"{base}{suffix}.wav")
        bank_path = os.path.join(folder, f"{base}{suffix}.nama-voices.json")
        if not os.path.exists(wav_path) and not os.path.exists(bank_path):
            return wav_path, bank_path
        number += 1


def save(conn, params: Dict[str, Any], default_folder: str = "") -> Dict[str, Any]:
    if conn is None:
        raise RuntimeError("索引が開かれていません。")
    prep = _prepare(conn, params)
    requested_ms = _crossfade_ms(params.get("crossfade_ms", params.get("crossfade")))
    mode = _mode(params)
    result = _synthesize_prepared(prep, requested_ms, mode)

    folder = str(params.get("folder") or default_folder or "").strip()
    if not folder:
        folder = os.path.dirname(str(prep["cons_row"].get("bank_path") or ""))
    if not folder:
        raise ValueError("保存先の素材フォルダが分かりません。")
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        raise ValueError(f"素材フォルダが見つかりません: {folder}")

    base = _safe_name(result["kana"])
    wav_path, bank_path = _unique_paths(folder, base)
    write_samples(wav_path, result["samples"])
    facts = core.read_wav(wav_path)

    vowel_unit = prep["vowel_unit"]
    pitch_src = vowel_unit.get("pitch")
    if isinstance(pitch_src, dict):
        pitch = {"midi": pitch_src.get("midi"), "hz": pitch_src.get("hz"),
                 "strength": pitch_src.get("strength", 0.0)}
    else:
        pitch = {"midi": None, "hz": None, "strength": 0.0}

    unit = core.Unit(
        result["kana"], list(result["phonemes"]), 0.0, round(facts.seconds, 6), "checked",
        [0.0, result["vowel_start"]],
    )
    bank = core.make_voicebank(facts, [unit], result["kana"], "alchemy", [pitch], song="錬成")
    bank["alchemy"] = {
        "method": "stage-a" if mode == "alchemy" else "simple",
        "requested_crossfade_ms": requested_ms,
        "crossfade_ms": result["join"]["crossfade_ms"],
        "consonant": _row_record(prep["cons_row"]),
        "vowel": _row_record(prep["vowel_row"]),
        "join": result["join"],
    }
    core.save_voicebank(bank_path, bank)

    unit_id = str((bank.get("units") or [{}])[0].get("id") or "u001")
    try:
        db.set_flags(conn, [{"bank_path": os.path.abspath(bank_path), "unit_id": unit_id}],
                     tags="錬成")
    except Exception as exc:  # noqa: BLE001 - surface the failure instead of a silent no-tag
        raise RuntimeError(f"タグ「錬成」を保存できませんでした: {exc}")

    out = _public_result(result)
    out.update({
        "wav_path": wav_path,
        "bank_path": bank_path,
        "folder": folder,
        "unit_id": unit_id,
        "name": result["kana"],
        "song": "錬成",
        "tags": "錬成",
        "mode": mode,
    })
    return out
