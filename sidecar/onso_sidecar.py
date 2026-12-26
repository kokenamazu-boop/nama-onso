"""JSON Lines sidecar for the Nama Onso DB window pilot (stage 1).

The GUI (`gui-tauri/`) speaks one JSON object per line over stdin/stdout.
Everything that touches the library lives here and calls the existing
``db.py`` / ``core.py`` / ``export_audio.py`` unchanged.

    request : {"id": 1, "method": "db.search", "params": {...}}
    response: {"id": 1, "ok": true, "result": ...}
              {"id": 1, "ok": false, "error": "..."}
    event   : {"event": "progress", "data": {...}}   (before the response)

stdout is reserved for JSON. Logs and tracebacks go to stderr.

Deliberate extensions over the spec table (all optional, result-only):
* ``db.rename`` also returns the previous aliases so the GUI can undo exactly.
* ``db.export_csv`` accepts ``favorites_only`` / ``include_hidden``.
* ``db.export_utau`` accepts ``name``, ``author``, ``vcv``, ``multiple``,
  ``favorites`` (same knobs as the tkinter dialog).
* ``db.build`` accepts several folders and emits one progress event per folder.
* ``wave.open`` can load an existing bank (``load_bank``) for the DB → waveform
  tab connection.
* ``wave.align`` runs in a worker thread and emits ``align`` / ``pitch`` progress.
* ``batch.run`` runs ``batch.run_folder`` in a worker thread and emits one
  ``batch`` progress event per file (start / done).
* ``curate.run`` runs ``curate.run`` in a worker thread and emits one
  ``curate`` progress event per analysed WAV (``done`` / ``total`` / ``name``).
* ``coverage.report`` returns ``coverage.report(folder, target)`` unchanged for
  the DB tab's coverage sub-view.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import traceback
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import alchemy  # noqa: E402
import batch  # noqa: E402
import core  # noqa: E402
import coverage  # noqa: E402
import curate  # noqa: E402
import db  # noqa: E402
import formant  # noqa: E402

PREVIEW_DIR = os.path.join(tempfile.gettempdir(), "nama_phoneme_preview")
DRAG_DIR = os.path.join(tempfile.gettempdir(), "nama_phoneme_drag")
EMIT_LOCK = threading.Lock()

BRIGHT_SCHEMA = """
CREATE TABLE IF NOT EXISTS unit_brightness (
    bank_path TEXT NOT NULL, unit_id TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    seg_start REAL NOT NULL DEFAULT 0, seg_end REAL NOT NULL DEFAULT 0,
    bright REAL,
    PRIMARY KEY (bank_path, unit_id)
);
"""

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


def log(*parts: Any) -> None:
    print(*parts, file=sys.stderr, flush=True)


def emit(payload: Dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with EMIT_LOCK:
        sys.stdout.buffer.write(data.encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()


def progress(**data: Any) -> None:
    emit({"event": "progress", "data": data})


def _decorate(row: dict) -> dict:
    """Add the two display-only values the table needs (spec section 3)."""
    row["note"] = db.midi_label(row.get("midi"))
    row["ms"] = round((float(row["end"]) - float(row["start"])) * 1000.0, 1)
    return row


def _number(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    return float(value)


def _flag(value: Any) -> Optional[bool]:
    if value is None:
        return None
    return bool(value)


def _unit_from(data: Dict[str, Any]) -> core.Unit:
    phonemes = data.get("phonemes") or []
    if isinstance(phonemes, str):
        phonemes = phonemes.split()
    starts = []
    for value in data.get("phoneme_starts") or []:
        try:
            starts.append(float(value))
        except (TypeError, ValueError):
            continue
    return core.Unit(
        str(data.get("name") or ""),
        [str(p) for p in phonemes],
        float(data.get("start") or 0.0),
        float(data.get("end") or 0.0),
        str(data.get("confidence") or ""),
        starts,
    )


def _unit_to(unit: core.Unit) -> Dict[str, Any]:
    return {
        "name": unit.name,
        "phonemes": list(unit.phonemes),
        "phoneme_starts": list(unit.phoneme_starts),
        "start": unit.start,
        "end": unit.end,
        "confidence": unit.confidence,
    }


def _pitch(data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return data if isinstance(data, dict) else {"midi": None, "hz": None, "strength": 0.0}


class Sidecar:
    def __init__(self) -> None:
        self.conn = None
        self.db_path = ""
        self.folder = ""
        self.wave_path = ""
        self.wave_facts: Optional[core.WavFacts] = None
        self.wave_bank_path = ""
        self.wave_model = "tifa-1.0-st"
        self.wave_song = ""
        self.wave_lyrics = ""
        self.wave_pitches: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------ state
    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001 - closing twice must not matter
                pass
        self.conn = None

    def _require(self):
        if self.conn is None:
            raise RuntimeError("索引が開かれていません。先にフォルダを開くか「索引を作る」を押してください。")
        return self.conn

    def _row(self, bank_path: str, unit_id: str) -> Optional[dict]:
        conn = self._require()
        row = conn.execute(ROW_SQL + " WHERE u.bank_path = ? AND u.unit_id = ?",
                           (bank_path, unit_id)).fetchone()
        if row is None:
            return None
        out = dict(zip(ROW_KEYS, row))
        out["display"] = core.display_name(out["name"], out["phonemes"])
        return _decorate(out)

    def _row_refs(self, params: Dict[str, Any]) -> List[dict]:
        refs = params.get("selected") or []
        return [{"bank_path": str(r.get("bank_path") or ""),
                 "unit_id": str(r.get("unit_id") or "")} for r in refs if r]

    # ------------------------------------------------------------ brightness
    def _ensure_bright_table(self, conn) -> None:
        conn.executescript(BRIGHT_SCHEMA)

    def _compute_brightness(self, conn) -> int:
        """Measure missing/stale vowel brightness rows and store them in the DB.

        A row is recomputed only when its vowel segment or source WAV changed.
        Unmeasurable rows are stored with NULL so they are not retried on every
        search, but rows whose source WAV cannot be found are not stored so the
        next search tries again once the WAV is back.
        """
        self._ensure_bright_table(conn)
        existing: Dict[Tuple[str, str], Tuple[str, float, float]] = {}
        for bank_path, unit_id, source, seg_start, seg_end in conn.execute(
                "SELECT bank_path, unit_id, source, seg_start, seg_end FROM unit_brightness"):
            existing[(bank_path, unit_id)] = (source or "", float(seg_start), float(seg_end))
        banks: Dict[str, Dict[str, dict]] = {}

        def bank_unit(bank_path: str, unit_id: str) -> Optional[dict]:
            if bank_path not in banks:
                mapping: Dict[str, dict] = {}
                try:
                    bank = core.load_voicebank(bank_path)
                    for item in bank.get("units") or []:
                        mapping[str(item.get("id") or "")] = item
                except Exception as exc:  # noqa: BLE001 - fall back to DB fields
                    log("brightness bank read failed:", os.path.basename(bank_path), repr(exc))
                banks[bank_path] = mapping
            return banks[bank_path].get(unit_id)

        tasks: List[Tuple[str, str, str, float, float]] = []
        current = set()
        for bank_path, unit_id, start, end, phonemes, source in conn.execute(
                "SELECT u.bank_path, u.unit_id, u.start, u.end, u.phonemes, b.source"
                " FROM units u JOIN banks b ON b.path = u.bank_path"):
            key = (bank_path, unit_id)
            current.add(key)
            unit = bank_unit(bank_path, unit_id)
            if unit is None:
                unit = {"start": start, "end": end, "phonemes": phonemes, "phoneme_starts": []}
            segment = formant.vowel_segment(unit)
            if segment is None:
                seg_start = seg_end = 0.0
            else:
                seg_start, seg_end = float(segment[0]), float(segment[1])
            source_text = source or ""
            previous = existing.get(key)
            if (previous is not None and previous[0] == source_text
                    and abs(previous[1] - seg_start) < 1e-6
                    and abs(previous[2] - seg_end) < 1e-6):
                if source_text and os.path.isfile(source_text):
                    continue
                # The source WAV is temporarily missing: fall through so the
                # cached row is dropped and retried on the next search.
            tasks.append((bank_path, unit_id, source_text, seg_start, seg_end))
        stale = [key for key in existing if key not in current]
        for bank_path, unit_id in stale:
            conn.execute("DELETE FROM unit_brightness WHERE bank_path = ? AND unit_id = ?",
                         (bank_path, unit_id))
        if stale:
            conn.commit()
        total = len(tasks)
        if total == 0:
            return 0
        progress(phase="bright", done=0, total=total)
        cache: Dict[Tuple[str, float, float], Optional[float]] = {}
        for index, (bank_path, unit_id, source_text, seg_start, seg_end) in enumerate(tasks, start=1):
            if not source_text or not os.path.isfile(source_text):
                # Original WAV not found: leave no row so a later search retries.
                conn.execute("DELETE FROM unit_brightness WHERE bank_path = ? AND unit_id = ?",
                             (bank_path, unit_id))
                progress(phase="bright", done=index, total=total)
                continue
            value: Optional[float] = None
            if seg_end > seg_start:
                cache_key = (source_text, round(seg_start, 6), round(seg_end, 6))
                if cache_key in cache:
                    value = cache[cache_key]
                else:
                    try:
                        value = formant.measure(source_text, seg_start, seg_end)
                    except Exception as exc:  # noqa: BLE001 - one bad row stays NULL
                        log("brightness failed:", os.path.basename(bank_path), repr(exc))
                        value = None
                    cache[cache_key] = value
            conn.execute(
                "INSERT OR REPLACE INTO unit_brightness"
                "(bank_path, unit_id, source, seg_start, seg_end, bright) VALUES (?,?,?,?,?,?)",
                (bank_path, unit_id, source_text, seg_start, seg_end, value))
            progress(phase="bright", done=index, total=total)
        conn.commit()
        return total

    def _bright_values(self, conn, rows: List[dict]) -> Dict[Tuple[str, str], Optional[float]]:
        keys = {(row["bank_path"], row["unit_id"]) for row in rows}
        if not keys:
            return {}
        out: Dict[Tuple[str, str], Optional[float]] = {}
        for bank_path, unit_id, bright in conn.execute(
                "SELECT bank_path, unit_id, bright FROM unit_brightness"):
            key = (bank_path, unit_id)
            if key in keys:
                out[key] = None if bright is None else float(bright)
        return out

    # --------------------------------------------------------------- methods
    def db_open(self, params: Dict[str, Any]) -> Dict[str, Any]:
        folder = str(params.get("folder") or "").strip()
        if not folder:
            raise ValueError("フォルダが空です。")
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            raise ValueError(f"フォルダが見つかりません: {folder}")
        db_path = os.path.join(folder, db.DB_DEFAULT)
        self.close()
        self.folder = folder
        self.db_path = db_path
        exists = os.path.isfile(db_path)
        banks = units = 0
        if exists:
            self.conn = db.connect(db_path)
            self._ensure_bright_table(self.conn)
            banks = self.conn.execute("SELECT COUNT(*) FROM banks").fetchone()[0]
            units = self.conn.execute("SELECT COUNT(*) FROM units").fetchone()[0]
        return {"db_path": db_path, "folder": folder, "exists": exists,
                "banks": banks, "units": units}

    def db_build(self, params: Dict[str, Any]) -> Dict[str, Any]:
        folders = [os.path.abspath(str(f)) for f in (params.get("folders") or []) if str(f).strip()]
        if not folders:
            raise ValueError("素材集フォルダを指定してください。")
        target = os.path.join(folders[0], db.DB_DEFAULT)
        if self.conn is None or self.db_path != target:
            self.close()
            self.conn = db.connect(target)
            self.db_path = target
            self.folder = folders[0]
        totals = {"banks": 0, "skipped": 0, "removed": 0, "units": 0}
        for index, folder in enumerate(folders, start=1):
            progress(phase="index", folder=folder, index=index, total=len(folders))
            info = db.index_folders(self.conn, [folder])
            for key in totals:
                totals[key] += int(info.get(key) or 0)
        banks = self.conn.execute("SELECT COUNT(*) FROM banks").fetchone()[0]
        units = self.conn.execute("SELECT COUNT(*) FROM units").fetchone()[0]
        progress(phase="index", folder="", index=len(folders), total=len(folders), done=True)
        self._compute_brightness(self.conn)
        return {**totals, "db_path": target, "folder": os.path.dirname(target),
                "banks_total": banks, "units_total": units}

    def db_search(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        self._compute_brightness(conn)
        sort = str(params.get("sort") or "name")
        descending = bool(params.get("descending"))
        db_sort = "name" if sort == "bright" else sort
        db_descending = False if sort == "bright" else descending
        rows = db.search(
            conn,
            name=str(params.get("name") or "").strip(),
            exact=bool(params.get("exact")),
            min_midi=_number(params.get("min_midi")),
            max_midi=_number(params.get("max_midi")),
            min_ms=_number(params.get("min_ms")),
            sort=db_sort,
            cons=str(params.get("cons") or "").strip(),
            vowel=str(params.get("vowel") or "").strip(),
            prev_vowel=str(params.get("prev_vowel") or "").strip(),
            next_cons=str(params.get("next_cons") or "").strip(),
            text=str(params.get("text") or "").strip(),
            hidden=_flag(params.get("hidden")),
            favorite=bool(params.get("favorite")),
            tags=str(params.get("tags") or "").strip(),
            descending=db_descending,
            song=str(params.get("song") or "").strip(),
        )
        bright = self._bright_values(conn, rows)
        for row in rows:
            row["bright"] = bright.get((row["bank_path"], row["unit_id"]))
        if sort == "bright":
            measured = [row for row in rows if row["bright"] is not None]
            missing = [row for row in rows if row["bright"] is None]
            measured.sort(key=lambda row: float(row["bright"]), reverse=descending)
            rows = measured + missing
        return {"rows": [_decorate(row) for row in rows]}

    def db_rename(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        bank_path = str(params.get("bank_path") or "")
        unit_id = str(params.get("unit_id") or "")
        name = str(params.get("name") or "")
        old = db.get_alias(conn, bank_path, unit_id)
        db.set_alias(conn, bank_path, unit_id, name)
        return {"old": old}

    def db_set_flags(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        rows = [{"bank_path": str(r.get("bank_path") or ""), "unit_id": str(r.get("unit_id") or "")}
                for r in (params.get("rows") or []) if r]
        changed = db.set_flags(
            conn, rows,
            favorite=_flag(params.get("favorite")),
            hidden=_flag(params.get("hidden")),
            tags=None if params.get("tags") is None else str(params.get("tags") or ""),
        )
        return {"changed": changed}

    def db_duplicates(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        cents = int(params.get("cents") or 25)
        length_ms = int(params.get("length_ms") or 40)
        groups = db.duplicates(conn, cents=cents, length_ms=length_ms)
        # db.duplicates returns db.search rows; add the same note/ms the table uses.
        for group in groups:
            group["keep"] = _decorate(group["keep"])
            group["drop"] = [_decorate(row) for row in group["drop"]]
        return {"groups": groups}

    def db_hide_duplicates(self, _params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        return {"hidden": db.hide_duplicates(conn)}

    def db_prepare_drag(self, params: Dict[str, Any]) -> Dict[str, Any]:
        row = self._row(str(params.get("bank_path") or ""), str(params.get("unit_id") or ""))
        if row is None:
            raise RuntimeError("候補が見つかりません。")
        tag = hashlib.sha1((row["bank_path"] + "|" + row["unit_id"]).encode("utf-8")).hexdigest()[:10]
        path = db.write_unit_wav(row, os.path.join(DRAG_DIR, tag))
        if not path:
            raise RuntimeError("ドラッグ用のWAVを作れませんでした（元WAVが見つかりません）。")
        return {"path": path}

    def db_preview(self, params: Dict[str, Any]) -> Dict[str, Any]:
        row = self._row(str(params.get("bank_path") or ""), str(params.get("unit_id") or ""))
        if row is None:
            raise RuntimeError("候補が見つかりません。")
        tag = hashlib.sha1((row["bank_path"] + "|" + row["unit_id"]).encode("utf-8")).hexdigest()[:10]
        path = db.write_unit_wav(row, PREVIEW_DIR, base_name=tag)
        if not path:
            raise RuntimeError("試聴用のWAVを作れませんでした（元WAVが見つかりません）。")
        return {"path": path}

    def db_export_wavs(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        out_dir = str(params.get("out_dir") or "").strip()
        if not out_dir:
            raise ValueError("書き出し先が空です。")
        os.makedirs(out_dir, exist_ok=True)
        refs = self._row_refs(params)
        if refs:
            written = 0
            for ref in refs:
                row = self._row(ref["bank_path"], ref["unit_id"])
                if row and db.write_unit_wav(row, out_dir, unique=True):
                    written += 1
            return {"written": written}
        pattern = str(params.get("pattern") or "{name}")
        return {"written": db.export_wavs(conn, out_dir, pattern=pattern)}

    def db_export_csv(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        out_path = str(params.get("out_path") or "").strip()
        if not out_path:
            raise ValueError("保存先が空です。")
        written = db.export_csv(conn, out_path,
                                favorites_only=bool(params.get("favorites_only")),
                                include_hidden=bool(params.get("include_hidden")))
        return {"written": written}

    def db_export_utau(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        out_dir = str(params.get("out_dir") or "").strip()
        if not out_dir:
            raise ValueError("書き出し先が空です。")
        return db.export_utau(
            conn, out_dir,
            name=str(params.get("name") or "NamaVoice"),
            author=str(params.get("author") or ""),
            vcv=bool(params.get("vcv")),
            multiple=bool(params.get("multiple")),
            favorites_only=bool(params.get("favorites")),
            min_ms=float(params.get("min_ms") or 0.0),
        )

    def db_export_library(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        out_path = str(params.get("out_path") or "").strip()
        if not out_path:
            raise ValueError("保存先が空です。")
        return {"path": db.export_library(conn, out_path)}

    def db_import_fonemudb(self, params: Dict[str, Any]) -> Dict[str, Any]:
        folder = str(params.get("folder") or "").strip()
        out_dir = str(params.get("out_dir") or "").strip()
        if not folder or not out_dir:
            raise ValueError("取り込み元と書き出し先を指定してください。")
        return db.import_fonemudb(folder, out_dir, song=str(params.get("song") or ""))

    def db_source(self, params: Dict[str, Any]) -> Dict[str, Any]:
        row = self._row(str(params.get("bank_path") or ""), str(params.get("unit_id") or ""))
        if row is None:
            raise RuntimeError("候補が見つかりません。")
        return {"source": row["source"], "start": row["start"], "end": row["end"],
                "name": row["display"], "bank_path": row["bank_path"],
                "exists": bool(row["source"]) and os.path.isfile(row["source"])}

    # ------------------------------------------------------------ waveform
    def _require_wave(self) -> core.WavFacts:
        if self.wave_facts is None:
            raise RuntimeError("先にWAVを開いてください。")
        return self.wave_facts

    def wave_open(self, params: Dict[str, Any]) -> Dict[str, Any]:
        path = str(params.get("path") or "").strip()
        if not path or not os.path.isfile(path):
            raise ValueError(f"WAVが見つかりません: {path}")
        facts = core.read_wav(path)
        if facts.frames <= 0:
            raise ValueError("空のWAVです。")
        bucket = core.peak_bucket_seconds(facts)
        grid = core.build_peak_grid(facts, bucket)
        default_bank = core.default_bank_path(path)
        bank_path = str(params.get("bank_path") or "").strip() or default_bank
        units_out: List[Dict[str, Any]] = []
        pitches_out: List[Dict[str, Any]] = []
        lyrics = ""
        model = "tifa-1.0-st"
        song = ""
        loaded = False
        if params.get("load_bank") and os.path.isfile(bank_path):
            bank = core.load_voicebank(bank_path)
            lyrics = str(bank.get("lyrics") or "")
            model = str(bank.get("model") or model)
            song = str(bank.get("song") or "")
            for unit in bank.get("units") or []:
                units_out.append({
                    "id": str(unit.get("id") or ""),
                    "name": str(unit.get("name") or ""),
                    "phonemes": str(unit.get("phonemes") or "").split(),
                    "phoneme_starts": list(unit.get("phoneme_starts") or []),
                    "start": float(unit.get("start") or 0.0),
                    "end": float(unit.get("end") or 0.0),
                    "confidence": str(unit.get("confidence") or "auto"),
                })
                pitches_out.append(_pitch(unit.get("pitch")))
            loaded = True

        self.wave_path = path
        self.wave_facts = facts
        self.wave_bank_path = bank_path
        self.wave_model = model
        self.wave_song = song
        self.wave_lyrics = lyrics
        self.wave_pitches = pitches_out

        return {
            "facts": {
                "path": facts.path,
                "seconds": facts.seconds,
                "sample_rate": facts.sample_rate,
                "channels": facts.channels,
                "sampwidth": facts.width,
                "frames": facts.frames,
                "peak": facts.peak,
                "sha256": facts.sha256,
            },
            "bank_path": bank_path,
            "bank_exists": os.path.isfile(bank_path),
            "peaks": {
                "bucket": bucket,
                "min": [round(lo, 5) for lo, _ in grid],
                "max": [round(hi, 5) for _, hi in grid],
            },
            "units": units_out,
            "pitches": pitches_out,
            "lyrics": lyrics,
            "model": model,
            "song": song,
            "bank_loaded": loaded,
        }

    def wave_align(self, params: Dict[str, Any]) -> Dict[str, Any]:
        facts = self._require_wave()
        path = self.wave_path
        model = self.wave_model
        lyrics = str(params.get("lyrics") or "").strip()
        if not lyrics:
            raise ValueError("歌詞を入力してください。ファイル名でも構いません。")

        result: Dict[str, Any] = {}
        failure: List[BaseException] = []

        def work() -> None:
            try:
                progress(phase="align", path=path)
                segs = core.run_align(path, lyrics, model)
                units = core.group_units(segs)
                units, warn = core.name_units(units, lyrics)
                units, note = core.trim_silence(units, facts)
                pitches = []
                total = len(units)
                for index, unit in enumerate(units, start=1):
                    progress(phase="pitch", index=index, total=total)
                    pitches.append(core.unit_pitch(facts, unit))
                result["units"] = [_unit_to(unit) for unit in units]
                result["pitches"] = pitches
                result["warn"] = warn
                result["note"] = note
                self.wave_pitches = pitches
                self.wave_lyrics = lyrics
            except BaseException as exc:  # noqa: BLE001 - forward to the response
                failure.append(exc)

        worker = threading.Thread(target=work, name="wave-align", daemon=True)
        worker.start()
        worker.join()
        if failure:
            raise failure[0]
        return result

    def wave_save(self, params: Dict[str, Any]) -> Dict[str, Any]:
        facts = self._require_wave()
        items = params.get("units") or []
        if not items:
            raise ValueError("保存するものがありません。先に音素を割り当ててください。")
        units = [_unit_from(item) for item in items]
        lyrics = str(params.get("lyrics") or "")
        if len(self.wave_pitches) == len(units):
            pitches = self.wave_pitches
        else:
            # A merge in the GUI changes the count; recompute rather than drop every pitch.
            pitches = [core.unit_pitch(facts, unit) for unit in units]
            self.wave_pitches = pitches
        bank = core.make_voicebank(facts, units, lyrics, self.wave_model, pitches, song=self.wave_song)
        core.save_voicebank(self.wave_bank_path, bank)
        self.wave_lyrics = lyrics
        pending = sum(1 for unit in units if unit.confidence != "checked")
        return {"bank_path": self.wave_bank_path, "pending": pending}

    def wave_export_rpp(self, params: Dict[str, Any]) -> Dict[str, Any]:
        facts = self._require_wave()
        items = params.get("units") or []
        if not items:
            raise ValueError("先に音素を割り当ててください。")
        units = [_unit_from(item) for item in items]
        path = os.path.splitext(facts.path)[0] + "_音素ラベル.rpp"
        core.write_reaper_project(path, facts.path, facts, units)
        return {"path": path}

    # --------------------------------------------------------------- batch
    def batch_run(self, params: Dict[str, Any]) -> Dict[str, Any]:
        folder = str(params.get("folder") or "").strip()
        if not folder:
            raise ValueError("フォルダを指定してください。")
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            raise ValueError(f"フォルダが見つかりません: {folder}")
        if params.get("list_only"):
            files = sorted(f for f in os.listdir(folder) if f.lower().endswith(batch.AUDIO_EXT))
            return {"folder": folder, "files": files, "total": len(files)}
        force = bool(params.get("force"))
        dry_run = bool(params.get("dry_run"))
        lyrics_mode = str(params.get("lyrics_mode") or "auto")
        if lyrics_mode not in ("auto", "name", "stem", "txt"):
            raise ValueError(f"歌詞モードが不明です: {lyrics_mode}")
        model = str(params.get("model") or "tifa-1.0-st")

        outcome: Dict[str, Any] = {}
        failure: List[BaseException] = []

        def work() -> None:
            try:
                def on_file(index: int, total: int, name: str) -> None:
                    progress(phase="batch", stage="start", index=index, total=total,
                             file=name, status="")

                def on_result(index: int, total: int, row: Dict[str, Any]) -> None:
                    progress(phase="batch", stage="done", index=index, total=total,
                             file=row.get("file", ""), status=row.get("status", ""))

                rows = batch.run_folder(
                    folder, force=force, dry_run=dry_run, lyrics_mode=lyrics_mode,
                    model=model, on_file=on_file, on_result=on_result,
                )
                outcome["results"] = rows
                outcome["report"] = "" if dry_run else batch.write_report(folder, rows)
            except BaseException as exc:  # noqa: BLE001 - forward to the response
                failure.append(exc)

        worker = threading.Thread(target=work, name="batch-run", daemon=True)
        worker.start()
        worker.join()
        if failure:
            raise failure[0]
        rows = outcome.get("results") or []
        ok = sum(1 for row in rows if row.get("status") == "OK")
        failed = sum(1 for row in rows if row.get("status") == "失敗")
        return {
            "folder": folder,
            "results": rows,
            "report": outcome.get("report") or "",
            "total": len(rows),
            "ok": ok,
            "failed": failed,
            "skipped": len(rows) - ok - failed,
            "dry_run": dry_run,
            "force": force,
            "lyrics_mode": lyrics_mode,
        }

    # -------------------------------------------------------------- curate
    def curate_run(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Stage 3 take curator (``curate.py`` unchanged).

        Parameters mirror the tkinter window: ``root`` / ``out`` / ``oto`` /
        ``fix`` / ``force`` / ``mode`` / ``split_note`` / ``write_prefix_map`` /
        ``name`` / ``author``. The return keeps the manifest and rerecord list;
        the per-take lists stay in the files on disk (``out``).
        """
        root = str(params.get("root") or "").strip()
        out = str(params.get("out") or "").strip()
        if not root:
            raise ValueError("元のWAVフォルダを選んでください。")
        if not out:
            raise ValueError("出力先フォルダを選んでください。")
        if not os.path.isdir(root):
            raise ValueError(f"フォルダがありません: {root}")
        mode = str(params.get("mode") or "two_take")
        if mode not in curate.MODES:
            raise ValueError(f"モードが不明です: {mode}")
        cfg = curate.Config(
            mode=mode,
            split_note=str(params.get("split_note") or curate.DEFAULT_SPLIT),
            write_prefix_map=bool(params.get("write_prefix_map", True)),
            name=str(params.get("name") or "").strip() or "Nama Onso",
            author=str(params.get("author") or ""),
        )
        oto = str(params.get("oto") or "").strip()
        fix = bool(params.get("fix"))
        force = bool(params.get("force"))

        outcome: Dict[str, Any] = {}
        failure: List[BaseException] = []

        def work() -> None:
            try:
                def on_progress(done: int, total: int, name: str) -> None:
                    progress(phase="curate", done=done, total=total, name=name)

                outcome["value"] = curate.run(
                    root, out, cfg, oto=oto, fix=fix, force=force, progress=on_progress,
                )
            except BaseException as exc:  # noqa: BLE001 - forward to the response
                failure.append(exc)

        worker = threading.Thread(target=work, name="curate-run", daemon=True)
        worker.start()
        worker.join()
        if failure:
            raise failure[0]
        result = outcome["value"]
        return {
            "out": result["out"],
            "manifest": result["manifest"],
            "rerecords": result["rerecords"],
        }

    # ----------------------------------------------------------- coverage
    def coverage_report(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Stage 3 coverage report (``coverage.py`` unchanged)."""
        folder = str(params.get("folder") or "").strip()
        if not folder:
            raise ValueError("フォルダを指定してください。")
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            raise ValueError(f"フォルダが見つかりません: {folder}")
        target = str(params.get("target") or "").strip()
        return coverage.report(folder, target or None)

    # -------------------------------------------------------------- alchemy
    def alchemy_candidates(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        result = alchemy.candidates(conn, params)
        return result

    def alchemy_preview(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        return alchemy.preview(conn, params)

    def alchemy_save(self, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = self._require()
        return alchemy.save(conn, params, default_folder=self.folder)

    # -------------------------------------------------------------- dispatch
    def dispatch(self, method: str, params: Dict[str, Any]) -> Any:
        handler = {
            "db.open": self.db_open,
            "db.build": self.db_build,
            "db.search": self.db_search,
            "db.rename": self.db_rename,
            "db.set_flags": self.db_set_flags,
            "db.duplicates": self.db_duplicates,
            "db.hide_duplicates": self.db_hide_duplicates,
            "db.prepare_drag": self.db_prepare_drag,
            "db.preview": self.db_preview,
            "db.export_wavs": self.db_export_wavs,
            "db.export_csv": self.db_export_csv,
            "db.export_utau": self.db_export_utau,
            "db.export_library": self.db_export_library,
            "db.import_fonemudb": self.db_import_fonemudb,
            "db.source": self.db_source,
            "wave.open": self.wave_open,
            "wave.align": self.wave_align,
            "wave.save": self.wave_save,
            "wave.export_rpp": self.wave_export_rpp,
            "batch.run": self.batch_run,
            "curate.run": self.curate_run,
            "coverage.report": self.coverage_report,
            "alchemy.candidates": self.alchemy_candidates,
            "alchemy.preview": self.alchemy_preview,
            "alchemy.save": self.alchemy_save,
        }.get(method)
        if handler is None:
            raise ValueError(f"unknown method: {method}")
        return handler(params)


def main() -> int:
    server = Sidecar()
    log("onso sidecar ready", ROOT)
    try:
        for raw in sys.stdin.buffer:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                log("bad request:", exc, line[:300])
                continue
            request_id = message.get("id")
            method = str(message.get("method") or "")
            params = message.get("params") or {}
            try:
                result = server.dispatch(method, params)
                emit({"id": request_id, "ok": True, "result": result})
            except Exception as exc:  # noqa: BLE001 - one bad call must not stop the server
                log(f"{method} failed:", repr(exc))
                log(traceback.format_exc())
                emit({"id": request_id, "ok": False, "error": str(exc)})
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        log("onso sidecar stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
