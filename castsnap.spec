# PyInstaller recipe. Build on each target system: uv run pyinstaller castsnap.spec
import re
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

# PyInstaller also collects plugins of Qt that the app never uses, and with them all of
# Qt Quick and Qt PDF. The app has its own translations, so those of Qt are not used either.
# The names differ per system: QtQml.framework, Qt6Qml.dll, libQt6Qml.so.6.
UNUSED = re.compile(
    r"(^|/)(lib)?Qt6?(Quick|Qml|Pdf|VirtualKeyboard)"
    r"|/platforminputcontexts/(lib)?qtvirtualkeyboardplugin\."
    r"|/imageformats/(lib)?qpdf\."
    r"|^PySide6/(Qt/)?translations/"
)


def used(entries):
    return [entry for entry in entries if not UNUSED.search(entry[0].replace("\\", "/"))]


analysis.binaries = used(analysis.binaries)
analysis.datas = used(analysis.datas)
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
