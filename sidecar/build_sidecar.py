"""Build the Python sidecar into a single Windows exe for Tauri packaging.

Run from anywhere:

    python sidecar/build_sidecar.py

Output:

    gui-tauri/src-tauri/binaries/onso_sidecar.exe

The Tauri bundle copies that file as a resource (see ``tauri.conf.json``), and
``src-tauri/src/lib.rs`` starts it instead of ``python sidecar/onso_sidecar.py``
when the app is installed. PyInstaller is a build-only dependency:

    pip install pyinstaller

Everything under ``build/sidecar-*`` is gitignored. The sidecar's runtime
behaviour is unchanged: JSON Lines on stdout, logs on stderr, and the same
method names.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys


def repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    root = repo_root()
    entry = os.path.join(root, "sidecar", "onso_sidecar.py")
    out_dir = os.path.join(root, "gui-tauri", "src-tauri", "binaries")
    build_dir = os.path.join(root, "build")
    dist_dir = os.path.join(build_dir, "sidecar-dist")
    work_dir = os.path.join(build_dir, "sidecar-work")
    spec_dir = os.path.join(build_dir, "sidecar-spec")

    parser = argparse.ArgumentParser(description="PyInstaller build for the onso sidecar")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="remove build/sidecar-* before building (PyInstaller does this by default too)",
    )
    args = parser.parse_args()

    if not os.path.isfile(entry):
        print(f"sidecar entry not found: {entry}", file=sys.stderr)
        return 1
    try:
        import PyInstaller  # noqa: F401
    except Exception:
        print(
            "PyInstaller is not installed. Run: pip install pyinstaller",
            file=sys.stderr,
        )
        return 1

    if args.clean:
        for path in (dist_dir, work_dir, spec_dir):
            shutil.rmtree(path, ignore_errors=True)

    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(build_dir, exist_ok=True)

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name",
        "onso_sidecar",
        # The sidecar inserts the repo root at run time; PyInstaller needs it
        # at analysis time so core/db/curate/batch/coverage are collected.
        "--paths",
        root,
    ]
    # The sidecar only needs stdlib + numpy. FCPE/onnxruntime and mvt stay
    # external (the task's "外部道具は同梱しない"). Excluding the optional
    # neural/plotting stack avoids PyInstaller pulling in tensorflow/scipy/
    # matplotlib through the onnxruntime hook and keeps the build deterministic.
    for module in (
        "onnxruntime",
        "tensorflow",
        "keras",
        "torch",
        "scipy",
        "matplotlib",
        "h5py",
        "pandas",
        "PIL",
        "grpc",
        "lz4",
        "fsspec",
        "tkinter",
        "_tkinter",
        "tkinterdnd2",
    ):
        command += ["--exclude-module", module]
    command += [
        "--distpath",
        dist_dir,
        "--workpath",
        work_dir,
        "--specpath",
        spec_dir,
        entry,
    ]
    print(" ".join(command), file=sys.stderr)
    result = subprocess.run(command)
    if result.returncode != 0:
        print("PyInstaller failed", file=sys.stderr)
        return result.returncode

    built = os.path.join(dist_dir, "onso_sidecar.exe")
    if not os.path.isfile(built):
        print(f"built exe not found: {built}", file=sys.stderr)
        return 1
    target = os.path.join(out_dir, "onso_sidecar.exe")
    shutil.copy2(built, target)
    size = os.path.getsize(target)
    print(f"wrote {target} ({size / (1024 * 1024):.1f} MiB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
