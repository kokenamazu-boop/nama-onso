"""End-to-end check of the distributed sidecar exe against real WAV material.

Run from the repo root:

    python tools/check_newgui_e2e.py --source D:\\path\\to\\wavs

The tool copies the first N (default 3) sorted WAV files from ``--source``
into a fresh temp folder outside the repo and drives the release sidecar
executable over JSON Lines (the same protocol ``gui-tauri/`` uses):

    wave.open -> wave.align -> move one boundary + check -> wave.save
    -> wave.open (load_bank) -> wave.export_rpp
    -> db.build -> db.search -> db.set_flags -> rebuild -> export_wavs/export_csv
    batch.run (list_only and run, on a second copy of the same WAVs)
    curate.run (synthetic takes only; no real material)

Materials are called ``mat1``..``mat3`` in the output; their file names and
readings are never printed. Source WAVs are only read and are checked by
SHA-256 before and after the run.

Exit code: 0 when every check passes, 1 when a check fails, 2 on bad input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import queue
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_EXE = os.path.join(ROOT, "gui-tauri", "src-tauri", "target", "release", "onso_sidecar.exe")
SMALL_KANA = set("ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ")

SYNTH_TAKES = {
    "あA3.wav": [("noise", 15, 0.003), ("tone", 320, 0.30)],
    "あC4.wav": [("noise", 15, 0.003), ("tone", 300, 0.30)],
    "かD4.wav": [("noise", 40, 0.003), ("noise", 30, 0.02), ("tone", 240, 0.30)],
    "かD#45.wav": [("noise", 10, 0.003), ("noise", 30, 0.50), ("tone", 240, 0.30)],
    "ざC4.wav": [("noise", 15, 0.003), ("low", 25, 0.15), ("noise", 60, 0.10),
                 ("tone", 200, 0.30)],
    "ざF4.wav": [("noise", 15, 0.003), ("low", 25, 0.15), ("noise", 40, 0.10),
                 ("tone", 200, 0.30)],
    "ぱE5.wav": [("noise", 15, 0.003), ("noise", 20, 0.10), ("tone", 200, 0.30)],
    "き1.wav": [("noise", 10, 0.003), ("tone", 90, 0.30)],
    "きA4.wav": [("noise", 15, 0.003), ("tone", 250, 0.30)],
    "くA4.wav": [("noise", 15, 0.003), ("tone", 250, 1.0)],
    "くB4.wav": [("noise", 15, 0.003), ("tone", 250, 0.30)],
}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wav_header(path: str) -> dict:
    with wave.open(path, "rb") as w:
        return {
            "seconds": w.getnframes() / float(w.getframerate()),
            "sample_rate": w.getframerate(),
            "channels": w.getnchannels(),
            "width": w.getsampwidth(),
            "frames": w.getnframes(),
        }


def wav_format_ok(path: str):
    try:
        with wave.open(path, "rb") as w:
            info = (w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes())
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    ok = info[0] == 44100 and info[1] == 3 and info[2] == 1 and info[3] > 0
    return ok, info


def split_mora(text: str) -> list:
    """Local copy of core.split_mora (keeps this check black-box)."""
    text = "".join(chr(ord(c) - 0x60) if 0x30A1 <= ord(c) <= 0x30F6 else c for c in text)
    chars = [c for c in text if not c.isspace() and c not in "、。,.!?！？"]
    out = []
    for c in chars:
        if c in SMALL_KANA and out:
            out[-1] += c
        else:
            out.append(c)
    return out


def write_take(path: str, segments, sr: int = 44100) -> None:
    rng = random.Random(20261031)
    frames = bytearray()
    n = 0
    for kind, ms, amp in segments:
        for _ in range(int(sr * ms / 1000)):
            if kind == "silence":
                v = 0.0
            elif kind == "tone":
                v = amp * math.sin(2 * math.pi * 220 * n / sr)
            elif kind == "low":
                v = amp * math.sin(2 * math.pi * 150 * n / sr)
            else:
                v = amp * (rng.random() * 2 - 1)
            frames += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
            n += 1
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(frames))


def pitch_stats(units: list, pitches: list) -> dict:
    """Pitch coverage. Candidates without a vowel (cl/N) carry no pitch by design."""
    missing = 0
    sources = {}
    midis = []
    no_vowel = 0
    short_vowel = 0
    vowel_units = 0
    missing_no_vowel = 0
    missing_short = 0
    missing_with_vowel = 0
    missing_spans = []
    for i, p in enumerate(pitches):
        unit = units[i] if i < len(units) else {}
        phonemes = unit.get("phonemes") or []
        span = float(unit.get("end") or 0) - float(unit.get("start") or 0)
        has_vowel = any(ph in ("a", "i", "u", "e", "o") for ph in phonemes)
        missing_p = not isinstance(p, dict) or p.get("hz") is None or p.get("midi") is None
        if not has_vowel:
            no_vowel += 1
        elif span < 0.05:
            short_vowel += 1
        else:
            vowel_units += 1
        if missing_p:
            missing += 1
            if not has_vowel:
                missing_no_vowel += 1
            elif span < 0.05:
                missing_short += 1
            else:
                missing_with_vowel += 1
                missing_spans.append(round(span, 3))
            continue
        key = str(p.get("source") or "none")
        sources[key] = sources.get(key, 0) + 1
        midis.append(float(p["midi"]))
    octave_like = 0
    median = None
    if midis:
        ordered = sorted(midis)
        median = round(ordered[len(ordered) // 2], 2)
        # Heuristic: 10+ semitones from the median looks like an octave jump.
        octave_like = sum(1 for m in midis if abs(m - median) >= 10.0)
    return {"total": len(pitches), "missing": missing, "no_vowel": no_vowel,
            "short_vowel": short_vowel, "vowel_units": vowel_units,
            "missing_no_vowel": missing_no_vowel, "missing_short": missing_short,
            "missing_with_vowel": missing_with_vowel, "missing_spans": missing_spans,
            "sources": sources, "octave_like": octave_like, "median_midi": median}


class Report:
    def __init__(self) -> None:
        self.checks = []
        self.issues = []

    def check(self, ok, name: str, detail: str = "") -> bool:
        ok = bool(ok)
        self.checks.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""), flush=True)
        return ok

    def info(self, name: str, detail: str = "") -> None:
        print(f"[info] {name}" + (f" :: {detail}" if detail else ""), flush=True)

    def issue(self, phenomenon: str, repro: str, file: str) -> None:
        self.issues.append({"phenomenon": phenomenon, "repro": repro, "file": file})
        print(f"[ISSUE] {phenomenon} :: repro={repro} :: file={file}", flush=True)


class Sidecar:
    """JSON Lines client for the sidecar executable (stderr kept off stdout)."""

    def __init__(self, exe: str, cwd: str) -> None:
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        self.proc = subprocess.Popen(
            [exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=cwd, env=env,
        )
        self.next_id = 1
        self.lines: "queue.Queue" = queue.Queue()
        self.stderr_lines = []
        self.last_events = []
        self._t_out = threading.Thread(target=self._read_stdout, daemon=True)
        self._t_err = threading.Thread(target=self._read_stderr, daemon=True)
        self._t_out.start()
        self._t_err.start()

    def _read_stdout(self) -> None:
        try:
            for raw in iter(self.proc.stdout.readline, b""):
                self.lines.put(raw)
        finally:
            self.lines.put(None)

    def _read_stderr(self) -> None:
        for raw in iter(self.proc.stderr.readline, b""):
            if len(self.stderr_lines) < 4000:
                self.stderr_lines.append(raw.decode("utf-8", "replace").rstrip())

    def call(self, method: str, timeout: float = 900.0, **params):
        request = {"id": self.next_id, "method": method, "params": params}
        self.next_id += 1
        self.last_events = []
        data = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
        self.proc.stdin.write(data)
        self.proc.stdin.flush()
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"{method} timed out after {timeout:.0f}s")
            try:
                raw = self.lines.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError(f"{method} timed out after {timeout:.0f}s")
            if raw is None:
                tail = " | ".join(self.stderr_lines[-5:])
                raise RuntimeError(f"sidecar closed during {method}: {tail}")
            message = json.loads(raw.decode("utf-8"))
            if message.get("event"):
                self.last_events.append(message)
                continue
            if message.get("id") == request["id"]:
                if not message.get("ok"):
                    raise RuntimeError(str(message.get("error")))
                return message.get("result")

    def close(self) -> int:
        try:
            self.proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        return self.proc.returncode


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=os.environ.get("NAMA_E2E_SOURCE", ""),
                        help="folder holding real WAV files (only read)")
    parser.add_argument("--exe", default=DEFAULT_EXE,
                        help="sidecar executable (default: release build)")
    parser.add_argument("--count", type=int, default=3, help="how many WAVs to copy (default 3)")
    parser.add_argument("--timeout", type=float, default=900.0,
                        help="per-request timeout in seconds (default 900)")
    parser.add_argument("--keep", action="store_true",
                        help="keep the temp work folder (default: remove it)")
    args = parser.parse_args(argv)

    source = os.path.abspath(args.source) if args.source else ""
    exe = os.path.abspath(args.exe)
    report = Report()

    if not os.path.isdir(source):
        print(f"source folder not found: {source or '(not given; use --source)'}")
        return 2
    if not os.path.isfile(exe):
        print(f"sidecar exe not found: {exe}")
        return 2

    exe_stat = os.stat(exe)
    report.info("exe", f"{exe} size={exe_stat.st_size} mtime={time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(exe_stat.st_mtime))} sha256={sha256_file(exe)}")

    names = sorted(n for n in os.listdir(source) if n.lower().endswith(".wav"))
    if len(names) < args.count:
        print(f"need {args.count} WAV files in {source}, found {len(names)}")
        return 2
    names = names[:args.count]
    labels = [f"mat{i + 1}" for i in range(len(names))]
    readings = [os.path.splitext(n)[0] for n in names]

    source_before = {label: sha256_file(os.path.join(source, n)) for label, n in zip(labels, names)}
    durations = {}
    mora_counts = {}
    for label, n in zip(labels, names):
        hdr = wav_header(os.path.join(source, n))
        durations[label] = hdr["seconds"]
        mora_counts[label] = len(split_mora(os.path.splitext(n)[0]))
        report.info(label, f"{hdr['seconds']:.2f}s sr={hdr['sample_rate']} ch={hdr['channels']} bits={hdr['width'] * 8} mora={mora_counts[label]}")

    work = tempfile.mkdtemp(prefix="nama-e2e-")
    report.info("work", work)
    align_dir = os.path.join(work, "align")
    batch_dir = os.path.join(work, "batch")
    curate_root = os.path.join(work, "curate", "takes")
    curate_out = os.path.join(work, "curate", "out")
    for folder in (align_dir, batch_dir, curate_root):
        os.makedirs(folder, exist_ok=True)

    align_copies = []
    batch_copies = []
    for n in names:
        dst = os.path.join(align_dir, n)
        shutil.copy2(os.path.join(source, n), dst)
        align_copies.append(dst)
        dst = os.path.join(batch_dir, n)
        shutil.copy2(os.path.join(source, n), dst)
        batch_copies.append(dst)
    copy_hashes = {p: sha256_file(p) for p in align_copies + batch_copies}

    client = None
    try:
        client = Sidecar(exe, work)
        total_candidates = 0
        bank_paths = []
        moved_refs = []

        # ---------------------------------------------------- wave pipeline
        for label, reading, copy, name in zip(labels, readings, align_copies, names):
            opened = client.call("wave.open", timeout=args.timeout, path=copy)
            facts = opened["facts"]
            report.check(abs(facts["seconds"] - durations[label]) < 1e-6,
                         f"{label} wave.open seconds", f"{facts['seconds']:.3f}")
            report.check(facts["sha256"] == source_before[label],
                         f"{label} wave.open sha256 equals source")
            report.check(facts["sample_rate"] == wav_header(copy)["sample_rate"],
                         f"{label} wave.open sample rate", str(facts["sample_rate"]))
            report.check(opened["units"] == [] and opened["bank_loaded"] is False,
                         f"{label} fresh open has no units/bank")
            peaks = opened["peaks"]
            report.check(len(peaks["min"]) == len(peaks["max"]) > 0,
                         f"{label} peak grid", f"buckets={len(peaks['min'])}")

            t0 = time.perf_counter()
            aligned = client.call("wave.align", timeout=args.timeout, lyrics=reading)
            elapsed = time.perf_counter() - t0
            events = list(client.last_events)
            align_ev = sum(1 for e in events if (e.get("data") or {}).get("phase") == "align")
            pitch_ev = sum(1 for e in events if (e.get("data") or {}).get("phase") == "pitch")

            units = aligned["units"]
            pitches = aligned["pitches"]
            count = len(units)
            total_candidates += count
            report.info(f"{label} wave.align", f"took={elapsed:.1f}s candidates={count} mora={mora_counts[label]} warn={bool(aligned.get('warn'))}")
            report.check(align_ev >= 1, f"{label} wave.align progress: align phase event", f"count={align_ev}")
            report.check(pitch_ev == count, f"{label} wave.align progress: pitch event per candidate",
                         f"events={pitch_ev} candidates={count}")
            report.check(count == mora_counts[label], f"{label} candidates match reading mora",
                         f"{count} vs {mora_counts[label]}")
            report.check(len(pitches) == count, f"{label} pitches count equals candidates", str(len(pitches)))
            report.info(f"{label} pitch stats", json.dumps(pitch_stats(units, pitches), ensure_ascii=True, sort_keys=True))

            bank_path = opened["bank_path"]
            bank_paths.append(bank_path)
            index = count // 2 if count else 0
            modified = [dict(u) for u in units]
            moved = None
            if count:
                unit = modified[index]
                begin, end = float(unit["start"]), float(unit["end"])
                if begin > 0.02:
                    moved = {"index": index, "kind": "start", "before": begin,
                             "value": round(begin - 0.008, 6)}
                    unit["start"] = moved["value"]
                else:
                    moved = {"index": index, "kind": "end", "before": end,
                             "value": round(min(float(facts["seconds"]), end + 0.008), 6)}
                    unit["end"] = moved["value"]
                unit["confidence"] = "checked"

            saved = client.call("wave.save", timeout=args.timeout, units=modified, lyrics=reading)
            report.check(saved.get("bank_path") == bank_path and os.path.isfile(bank_path),
                         f"{label} wave.save wrote bank", f"pending={saved.get('pending')}")
            report.check(saved.get("pending") == count - 1,
                         f"{label} wave.save pending count", f"{saved.get('pending')} vs {count - 1}")

            reopened = client.call("wave.open", timeout=args.timeout, path=copy,
                                   bank_path=bank_path, load_bank=True)
            loaded_units = reopened.get("units") or []
            report.check(reopened.get("bank_loaded") is True,
                         f"{label} wave.open load_bank")
            report.check(len(loaded_units) == count,
                         f"{label} reopened unit count", f"{len(loaded_units)} vs {count}")
            if moved and len(loaded_units) == count:
                got_unit = loaded_units[moved["index"]]
                got = float(got_unit[moved["kind"]])
                report.check(abs(got - moved["value"]) < 1e-5,
                             f"{label} moved boundary persisted",
                             f"{moved['kind']} {moved['before']:.4f}->{moved['value']:.4f} got {got:.4f}")
                report.check(got_unit.get("confidence") == "checked",
                             f"{label} checked flag persisted", str(got_unit.get("confidence")))
                others = all(u.get("confidence") == "auto"
                             for i, u in enumerate(loaded_units) if i != moved["index"])
                report.check(others, f"{label} remaining candidates stay auto")
                ref = {
                    "label": label,
                    "bank_path": bank_path,
                    "unit_id": str(got_unit.get("id") or ""),
                    "start": float(got_unit["start"]),
                    "end": float(got_unit["end"]),
                }
                moved_refs.append(ref)

            exported = client.call("wave.export_rpp", timeout=args.timeout, units=loaded_units)
            rpp = str(exported.get("path") or "")
            rpp_size = os.path.getsize(rpp) if rpp and os.path.isfile(rpp) else 0
            rpp_head = ""
            if rpp_size:
                with open(rpp, encoding="utf-8") as fh:
                    rpp_head = fh.read(32)
            report.check(rpp_size > 0 and rpp_head.startswith("<REAPER_PROJECT"),
                         f"{label} wave.export_rpp written", f"bytes={rpp_size}")

        # ------------------------------------------------------ db pipeline
        built = client.call("db.build", timeout=args.timeout, folders=[align_dir])
        build_ev = sum(1 for e in client.last_events if (e.get("data") or {}).get("phase") == "index")
        report.check(build_ev >= 1, "db.build progress events", f"count={build_ev}")
        report.check(built.get("banks") == len(names), "db.build indexed all saved banks",
                     f"banks={built.get('banks')} units={built.get('units')}")
        report.check(built.get("units") == total_candidates, "db.build unit count",
                     f"{built.get('units')} vs {total_candidates}")

        searched = client.call("db.search", timeout=args.timeout)
        rows = searched["rows"]
        report.check(len(rows) == total_candidates, "db.search count equals saved candidates",
                     f"{len(rows)} vs {total_candidates}")
        for ref in moved_refs:
            hits = [r for r in rows
                    if r["bank_path"] == ref["bank_path"] and r["unit_id"] == ref["unit_id"]]
            ok = (len(hits) == 1
                  and abs(float(hits[0]["start"]) - ref["start"]) < 1e-5
                  and abs(float(hits[0]["end"]) - ref["end"]) < 1e-5
                  and int(hits[0].get("checked") or 0) == 1)
            report.check(ok, f"{ref['label']} db row keeps moved boundary and checked",
                         f"start={hits[0]['start'] if hits else None} end={hits[0]['end'] if hits else None}")

        target = {"bank_path": rows[0]["bank_path"], "unit_id": rows[0]["unit_id"]}
        changed = client.call("db.set_flags", timeout=args.timeout, rows=[target], favorite=True)
        report.check(changed.get("changed") == 1, "db.set_flags favorite changed one", str(changed))
        fav = client.call("db.search", timeout=args.timeout, favorite=True)["rows"]
        ok = (len(fav) == 1 and fav[0]["bank_path"] == target["bank_path"]
              and fav[0]["unit_id"] == target["unit_id"] and int(fav[0].get("favorite") or 0) == 1)
        report.check(ok, "db.search favorite=True returns the starred row", f"count={len(fav)}")

        stamp = time.time() + 5.0
        for path in bank_paths:
            if os.path.isfile(path):
                os.utime(path, (stamp, stamp))
        rebuilt = client.call("db.build", timeout=args.timeout, folders=[align_dir])
        report.check(rebuilt.get("banks") == len(names), "db rebuild re-indexed every bank",
                     f"banks={rebuilt.get('banks')} skipped={rebuilt.get('skipped')}")
        rows2 = client.call("db.search", timeout=args.timeout)["rows"]
        report.check(len(rows2) == len(rows), "db rebuild keeps row count",
                     f"{len(rows2)} vs {len(rows)}")
        fav2 = client.call("db.search", timeout=args.timeout, favorite=True)["rows"]
        ok = (len(fav2) == 1 and fav2[0]["bank_path"] == target["bank_path"]
              and fav2[0]["unit_id"] == target["unit_id"] and int(fav2[0].get("favorite") or 0) == 1)
        report.check(ok, "favorite survives index rebuild", f"count={len(fav2)}")

        export_dir = os.path.join(work, "export_wavs")
        exported_wavs = client.call("db.export_wavs", timeout=args.timeout, out_dir=export_dir)
        written = int(exported_wavs.get("written") or 0)
        exported_files = sorted(n for n in os.listdir(export_dir) if n.lower().endswith(".wav"))
        report.check(written == len(rows2), "db.export_wavs count equals visible rows",
                     f"{written} vs {len(rows2)}")
        report.check(len(exported_files) == written, "db.export_wavs file count",
                     f"{len(exported_files)} vs {written}")
        bad = [n for n in exported_files if not wav_format_ok(os.path.join(export_dir, n))[0]]
        report.check(not bad, "db.export_wavs format 44.1kHz/24bit/mono",
                     f"checked={len(exported_files)} bad={len(bad)}")

        csv_path = os.path.join(work, "phonemes.csv")
        csv_info = client.call("db.export_csv", timeout=args.timeout, out_path=csv_path)
        csv_written = int(csv_info.get("written") or 0)
        report.check(csv_written == len(rows2), "db.export_csv row count",
                     f"{csv_written} vs {len(rows2)}")
        header = ""
        if os.path.isfile(csv_path):
            with open(csv_path, encoding="utf-8-sig") as fh:
                header = fh.readline().strip()
        report.check(header.startswith("name,phonemes,cons,vowel"), "db.export_csv header",
                     header[:40])

        # --------------------------------------------------------- batch.run
        listed = client.call("batch.run", timeout=args.timeout, folder=batch_dir, list_only=True)
        report.check(listed.get("total") == len(names) and set(listed.get("files") or []) == set(names),
                     "batch.run list_only lists the copies", f"total={listed.get('total')}")
        t0 = time.perf_counter()
        ran = client.call("batch.run", timeout=args.timeout, folder=batch_dir)
        batch_seconds = time.perf_counter() - t0
        batch_events = [e for e in client.last_events if (e.get("data") or {}).get("phase") == "batch"]
        done_events = sum(1 for e in batch_events if (e.get("data") or {}).get("stage") == "done")
        report.check(ran.get("total") == len(names) and ran.get("ok") == len(names)
                     and ran.get("failed") == 0 and ran.get("skipped") == 0,
                     "batch.run executed every file",
                     f"total={ran.get('total')} ok={ran.get('ok')} failed={ran.get('failed')} "
                     f"skipped={ran.get('skipped')} took={batch_seconds:.1f}s")
        report.check(bool(ran.get("report")) and os.path.isfile(str(ran.get("report"))),
                     "batch.run report written")
        report.check(done_events == len(names), "batch.run progress done events per file",
                     f"done={done_events}")
        for row in ran.get("results") or []:
            if row.get("status") != "OK":
                report.issue(f"batch status: {row.get('status')}",
                             "python tools/check_newgui_e2e.py --source <folder>",
                             f"sidecar/batch.py ({row.get('note', '')})")

        # -------------------------------------------------------- curate.run
        take_hashes = {}
        for take_name, segments in SYNTH_TAKES.items():
            path = os.path.join(curate_root, take_name)
            write_take(path, segments)
            take_hashes[path] = sha256_file(path)
        t0 = time.perf_counter()
        cur = client.call("curate.run", timeout=args.timeout, root=curate_root,
                          out=curate_out, mode="two_take", name="Nama Onso")
        curate_seconds = time.perf_counter() - t0
        summary = ((cur.get("manifest") or {}).get("summary") or {})
        report.info("curate.run", f"took={curate_seconds:.1f}s out={cur.get('out')}")
        report.check(summary.get("aliases") == 6 and summary.get("selected") == 12
                     and summary.get("rejected") == 2,
                     "curate.run synthetic two_take summary",
                     f"aliases={summary.get('aliases')} selected={summary.get('selected')} "
                     f"rejected={summary.get('rejected')}")
        report.check(len(cur.get("rerecords") or []) >= 1, "curate.run rerecord list",
                     f"rerecords={len(cur.get('rerecords') or [])}")
        out_wav_dir = os.path.join(curate_out, "wav")
        out_wavs = os.listdir(out_wav_dir) if os.path.isdir(out_wav_dir) else []
        report.check(len(out_wavs) == 9, "curate.run wrote 9 selected wav copies",
                     f"{len(out_wavs)}")
        curate_events = [e for e in client.last_events if (e.get("data") or {}).get("phase") == "curate"]
        report.check(len(curate_events) >= 1, "curate.run progress events",
                     f"count={len(curate_events)}")
        report.check(all(sha256_file(p) == h for p, h in take_hashes.items()),
                     "curate.run left synthetic takes unchanged")

    finally:
        if client is not None:
            code = client.close()
            report.info("sidecar exit code", str(code))
            report.check(code == 0, "sidecar exited cleanly", f"code={code}")
            tracebacks = sum(1 for line in client.stderr_lines if "Traceback" in line)
            report.check(tracebacks == 0, "sidecar stderr has no traceback",
                         f"lines={len(client.stderr_lines)} tracebacks={tracebacks}")

    report.check(all(sha256_file(os.path.join(source, n)) == source_before[label]
                     for label, n in zip(labels, names)),
                 "source WAV SHA-256 unchanged after run")
    report.check(all(sha256_file(p) == h for p, h in copy_hashes.items()),
                 "temp WAV copies SHA-256 unchanged after run")

    failed = [c for c in report.checks if not c[1]]
    print(f"SUMMARY checks={len(report.checks)} passed={len(report.checks) - len(failed)} "
          f"failed={len(failed)} issues={len(report.issues)}")
    for name, _, detail in failed:
        print(f"  FAIL: {name} :: {detail}")
    for issue in report.issues:
        print(f"  ISSUE: {issue['phenomenon']} :: {issue['repro']} :: {issue['file']}")

    if args.keep:
        print(f"work folder kept: {work}")
    else:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
