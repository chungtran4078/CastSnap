"""Start the packaged app and check that it opens a project and shows its video.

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

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from video_factory import make_video  # noqa: E402

DIST = ROOT / "dist"
PROGRAMS = {
    "darwin": DIST / "CastSnap.app" / "Contents" / "MacOS" / "CastSnap",
    "win32": DIST / "CastSnap" / "CastSnap.exe",
    "linux": DIST / "CastSnap" / "CastSnap",
}
START_S = 90
STAY_S = 3
# The video has a frame every 40 ms. Asked for a time in between, the app shows the frame
# before it, and saves the time of that frame once the picture is really on screen.
ASKED_MS, SHOWN_MS = 1010, 1000
PROJECT = f"""version = 1

[video]
last_file = "video.mp4"
last_position_ms = {ASKED_MS}
"""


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
        make_video(project / "video.mp4", range(0, 3000, 40))
        file = project / "castsnap.toml"
        file.write_text(PROJECT, "utf-8")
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
                problem = watch(app, file)
            finally:
                app.kill()
                app.wait()
        if problem:
            print(problem, log.read_text("utf-8", errors="replace"), sep="\n")
            return 1
    print("The packaged app started, opened a project and showed its video.")
    return 0


def watch(app: subprocess.Popen[bytes], file: Path) -> str:
    """Wait for the app to report the frame on screen in ``file``; return what went wrong."""
    deadline = time.monotonic() + START_S
    while f"last_position_ms = {SHOWN_MS}\n" not in file.read_text("utf-8"):
        if app.poll() is not None:
            return f"The app ended with code {app.returncode} before it showed the video."
        if time.monotonic() > deadline:
            return f"The app did not show the video within {START_S} seconds."
        time.sleep(1)
    time.sleep(STAY_S)
    if app.poll() is not None:
        return f"The app ended with code {app.returncode} after it showed the video."
    return ""


if __name__ == "__main__":
    sys.exit(main())
