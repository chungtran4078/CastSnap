# PyInstaller recipe. Build on each target system: uv run pyinstaller castsnap.spec
import sys

analysis = Analysis(
    ["src/castsnap/app.py"],
    pathex=["src"],
    # Pillow and PySide6 pull these in although the app never uses them.
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore"],
)
archive = PYZ(analysis.pure)
program = EXE(
    archive,
    analysis.scripts,
    exclude_binaries=True,
    name="CastSnap",
    console=False,
)
folder = COLLECT(program, analysis.binaries, analysis.datas, name="CastSnap")

if sys.platform == "darwin":
    app = BUNDLE(
        folder,
        name="CastSnap.app",
        bundle_identifier="io.github.chungtran4078.castsnap",
        info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "0.1.0"},
    )
