"""Cross-platform end-to-end test of the managed installer.

Builds nothing itself: expects a built wheel in dist/ (the CI job builds it
first). Exercises the full lifecycle on the current OS:

  1. fresh install  -> launcher exists and runs
  2. reinstall      -> two-slot swap, launcher still works
  3. uninstall      -> runtime removed, user data preserved, launcher gone

Exit 0 on success; prints E2E-OK. Runs on Linux, macOS, and Windows.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "install-custodian.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(INSTALLER), *args],
        capture_output=True,
        text=True,
    )


def main() -> int:
    wheels = sorted((ROOT / "dist").glob("*.whl"))
    assert len(wheels) == 1, f"expected exactly one wheel in dist/, found {wheels}"
    wheel = wheels[0]

    work = Path(tempfile.mkdtemp(prefix="custodian-e2e-"))
    runtime, bindir = work / "runtime", work / "bin"

    # 1. fresh install
    r = _run("--package", str(wheel), "--runtime-root", str(runtime), "--bin-dir", str(bindir))
    if r.returncode != 0:
        print("FRESH-INSTALL FAILED:\n" + r.stdout + r.stderr)
        return 1
    print("fresh install: OK")

    launcher = bindir / ("custodian.cmd" if os.name == "nt" else "custodian")
    assert launcher.exists() or launcher.is_symlink(), f"launcher missing: {launcher}"
    v = subprocess.run([str(launcher), "--version"], capture_output=True, text=True)
    if v.returncode != 0:
        print(f"LAUNCHER FAILED:\n{v.stdout}\n{v.stderr}")
        return 1
    print(f"launcher --version: OK ({v.stdout.strip() or v.stderr.strip()})")
    assert "custodian" in (v.stdout + v.stderr).lower()

    # 2. reinstall (two-slot swap)
    r = _run("--package", str(wheel), "--runtime-root", str(runtime), "--bin-dir", str(bindir))
    if r.returncode != 0:
        print("REINSTALL FAILED:\n" + r.stdout + r.stderr)
        return 1
    v = subprocess.run([str(launcher), "--version"], capture_output=True, text=True)
    if v.returncode != 0:
        print(f"LAUNCHER AFTER REINSTALL FAILED:\n{v.stdout}\n{v.stderr}")
        return 1
    print("reinstall (two-slot swap): OK")

    # 3. uninstall -> user data preserved, runtime quarantined
    marker = work / "home" / ".custodian" / "vaults" / "KEEP"
    marker.parent.mkdir(parents=True)
    marker.write_bytes(b"preserve\x00data")
    env = dict(os.environ, HOME=str(work / "home")) if os.name != "nt" else os.environ
    r = subprocess.run(
        [sys.executable, str(INSTALLER), "--runtime-root", str(runtime), "--bin-dir", str(bindir), "--uninstall"],
        capture_output=True, text=True, env=env,
    )
    if r.returncode != 0:
        print("UNINSTALL FAILED:\n" + r.stdout + r.stderr)
        return 1
    if runtime.exists():
        print("UNINSTALL FAILED: runtime root still exists")
        return 1
    if marker.read_bytes() != b"preserve\x00data":
        print("UNINSTALL FAILED: user data marker was not preserved")
        return 1
    if launcher.exists() or launcher.is_symlink():
        print("UNINSTALL FAILED: launcher still present")
        return 1
    print("uninstall (data preserved, launcher removed): OK")

    print("E2E-OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
