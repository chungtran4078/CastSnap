"""Start the packaged app and check that it opens a project.

This catches a build that lacks a file or a library, which no other test would notice.
Run after PyInstaller: uv run python packaging/smoke_test.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DIST = Path(__file__).parent.parent / "dist"
PROGRAMS = {
    "darwin": DIST / "CastSnap.app" / "Contents" / "MacOS" / "CastSnap",
    "win32": DIST / "CastSnap" / "CastSnap.exe",
    "linux": DIST / "CastSnap" / "CastSnap",
}
START_S = 90
STAY_S = 3


def main() -> int:
    bundle = DIST / ("CastSnap.app" if sys.platform == "darwin" else "CastSnap")
    if not any(bundle.rglob("*ffmpegmediaplugin*")):
        print("The FFmpeg plugin of Qt is missing: no video would play.")
        return 1
    # Windows may keep files locked for a moment after the app has ended.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        project = folder / "project"
        project.mkdir()
        environment = {
            **os.environ,
            "QT_QPA_PLATFORM": "offscreen",
            # Leave the settings of an installed CastSnap alone.
            "CASTSNAP_SETTINGS": str(folder / "settings.ini"),
        }
        log = folder / "log.txt"
        with log.open("wb") as output:
            app = subprocess.Popen(
                [PROGRAMS[sys.platform], str(project)],
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            try:
                problem = watch(app, project / "castsnap.toml")
            finally:
                app.kill()
                app.wait()
        if problem:
            print(problem, log.read_text("utf-8", errors="replace"), sep="\n")
            return 1
    print("The packaged app started and opened a project.")
    return 0


def watch(app: subprocess.Popen[bytes], file: Path) -> str:
    """Wait for the app to create ``file`` and keep running; return what went wrong."""
    deadline = time.monotonic() + START_S
    while not file.exists():
        if app.poll() is not None:
            return f"The app ended with code {app.returncode} before it opened the project."
        if time.monotonic() > deadline:
            return f"The app did not open the project within {START_S} seconds."
        time.sleep(0.2)
    time.sleep(STAY_S)
    if app.poll() is not None:
        return f"The app ended with code {app.returncode} after it opened the project."
    return ""


if __name__ == "__main__":
    sys.exit(main())
