# PyInstaller recipe. Build on each target system: uv run pyinstaller castsnap.spec
import sys

from castsnap import __version__

analysis = Analysis(
    ["src/castsnap/app.py"],
    pathex=["src"],
    datas=[
        ("src/castsnap/assets", "castsnap/assets"),
        ("src/castsnap/locales", "castsnap/locales"),
    ],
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
    icon="packaging/castsnap.ico" if sys.platform == "win32" else None,
)
folder = COLLECT(program, analysis.binaries, analysis.datas, name="CastSnap")

if sys.platform == "darwin":
    app = BUNDLE(
        folder,
        name="CastSnap.app",
        icon="packaging/castsnap.icns",
        bundle_identifier="io.github.chungtran4078.castsnap",
        info_plist={
            "NSHighResolutionCapable": True,
            "CFBundleShortVersionString": __version__,
            # Lets macOS show its own dialogs in these languages.
            "CFBundleLocalizations": ["en", "vi", "ru", "ja", "zh-Hans"],
        },
    )
