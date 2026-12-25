"""Project model and castsnap.toml persistence."""

from __future__ import annotations

import contextlib
import os
import re
import unicodedata
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any

import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import AoT

from castsnap.core.errors import ProjectError
from castsnap.core.geometry import Region
from castsnap.core.naming import IMAGE_SUFFIXES, name_key, sanitize_name, unique_folder
from castsnap.i18n import tr

PROJECT_FILE = "castsnap.toml"
# The name used by the first versions.
OLD_PROJECT_FILE = "project.toml"
FORMAT_VERSION = 1
HOTKEYS = tuple("123456789")
MODES = ("full", "region")
FORMATS = ("png", "jpg")
MAX_OFFSET_MS = 5000
AUTO_MODES = ("off", "frame", "interval")
MIN_INTERVAL_MS, MAX_INTERVAL_MS = 10, 3_600_000


@dataclass(slots=True)
class CaptureSettings:
    mode: str = "full"
    region: Region | None = None
    format: str = "png"
    offset_ms: int = 0
    # Capture while the video plays: never, every frame, or at a fixed interval.
    auto: str = "off"
    auto_interval_ms: int = 500


@dataclass(slots=True)
class VideoState:
    last_file: str = ""
    last_position_ms: int = 0


@dataclass(slots=True)
class Character:
    name: str
    folder: str
    hotkey: str = ""
    # A capture area of its own; without one the common setting applies.
    region: Region | None = None
    # Whether automatic capture includes this character.
    auto: bool = True


@dataclass(slots=True)
class Project:
    root: Path
    capture: CaptureSettings = field(default_factory=CaptureSettings)
    video: VideoState = field(default_factory=VideoState)
    characters: list[Character] = field(default_factory=list)
    # Last text read from or written to disk; reveals edits made in another program.
    _text: str = field(default="", repr=False)

    # --- opening and saving -------------------------------------------------

    @property
    def file(self) -> Path:
        return self.root / PROJECT_FILE

    @classmethod
    def open(cls, root: Path) -> Project:
        """Load the project in ``root``, creating castsnap.toml if there is none."""
        if not root.is_dir():
            raise ProjectError(tr("error.project_missing", path=root))
        root = root.resolve()
        project = cls(root)
        _adopt_old_file(root)
        if project.file.exists():
            project._text = _read_text(project.file)
            project._load(_parse(project._text, project.file))
        else:
            project.save()
        return project

    def save(self) -> None:
        """Write castsnap.toml atomically, keeping the user's comments and extra keys."""
        text = _read_text(self.file) if self.file.exists() else self._text
        # A file that was broken in another editor raises here and stays untouched.
        document = _parse(text, self.file)
        _check_version(document, self.file)
        self._store(document)
        new_text = tomlkit.dumps(document)
        if new_text != text or not self.file.exists():
            _write_atomically(self.file, new_text)
        self._text = new_text

    def _load(self, document: Mapping[str, Any]) -> None:
        _check_version(document, self.file)
        read = _Reader(self.file)

        capture = read.table(document, "capture")
        self.capture = CaptureSettings(
            mode=read.choice(capture, "capture.mode", MODES, "full"),
            region=read.region(capture, "capture.region"),
            format=read.choice(capture, "capture.format", FORMATS, "png"),
            offset_ms=read.integer(capture, "capture.offset_ms", 0),
            auto=read.choice(capture, "capture.auto", AUTO_MODES, "off"),
            auto_interval_ms=read.integer(
                capture, "capture.auto_interval_ms", 500, MIN_INTERVAL_MS, MAX_INTERVAL_MS
            ),
        )
        video = read.table(document, "video")
        self.video = VideoState(
            last_file=read.text(video, "video.last_file", ""),
            last_position_ms=max(0, read.integer(video, "video.last_position_ms", 0)),
        )
        self.characters = []
        entries = document.get("characters", [])
        if not isinstance(entries, list) or not all(isinstance(e, Mapping) for e in entries):
            raise read.error("characters", tr("problem.character_list"))
        for entry in entries:
            self._load_character(entry, read)

    def _load_character(self, entry: Mapping[str, Any], read: _Reader) -> None:
        name = read.text(entry, "characters.name", "").strip()
        if not name:
            raise read.error("characters.name", tr("problem.empty"))
        folder = read.text(entry, "characters.folder", "") or sanitize_name(name)
        if folder != sanitize_name(folder):
            raise read.error("characters.folder", tr("problem.folder_name", folder=folder))
        if name_key(folder) in {name_key(taken) for taken in self._taken_folders()}:
            raise read.error("characters.folder", tr("problem.folder_twice", folder=folder))
        hotkey = read.text(entry, "characters.hotkey", "")
        if hotkey and hotkey not in HOTKEYS:
            raise read.error("characters.hotkey", tr("problem.hotkey"))
        if hotkey and any(other.hotkey == hotkey for other in self.characters):
            raise read.error("characters.hotkey", tr("problem.hotkey_twice", key=hotkey))
        region = read.region(entry, "characters.region")
        auto = read.boolean(entry, "characters.auto", True)
        self.characters.append(Character(name, folder, hotkey, region, auto))

    def _store(self, document: tomlkit.TOMLDocument) -> None:
        _assign(document, "version", FORMAT_VERSION)
        capture = _subtable(document, "capture")
        _assign(capture, "mode", self.capture.mode)
        if self.capture.region is not None:
            _assign(capture, "region", self.capture.region.as_list())
        _assign(capture, "format", self.capture.format)
        _assign(capture, "offset_ms", self.capture.offset_ms)
        defaults = CaptureSettings()
        _assign(capture, "auto", self.capture.auto, defaults.auto)
        _assign(
            capture, "auto_interval_ms", self.capture.auto_interval_ms, defaults.auto_interval_ms
        )
        video = _subtable(document, "video")
        _assign(video, "last_file", self.video.last_file)
        _assign(video, "last_position_ms", self.video.last_position_ms)
        self._store_characters(document)

    def _store_characters(self, document: tomlkit.TOMLDocument) -> None:
        existing = document.get("characters")
        if not isinstance(existing, AoT):
            # Missing, or an inline array, which cannot hold [[characters]] tables.
            if existing is not None:
                del document["characters"]
            if not self.characters:
                return
            document.add(tomlkit.nl())
            existing = tomlkit.aot()
            document["characters"] = existing
            existing = document["characters"]

        def folder_of(table: Mapping[str, Any]) -> str:
            return str(table.get("folder") or sanitize_name(str(table.get("name", ""))))

        wanted = {character.folder for character in self.characters}
        for index in reversed(range(len(existing))):
            if folder_of(existing[index]) not in wanted:
                del existing[index]
        tables = {folder_of(table): table for table in existing}
        for character in self.characters:
            table = tables.get(character.folder)
            is_new = table is None
            if table is None:
                table = tomlkit.table()
            _assign(table, "name", character.name)
            _assign(table, "folder", character.folder)
            _assign(table, "hotkey", character.hotkey)
            _assign(table, "auto", character.auto, True)
            if character.region is not None:
                _assign(table, "region", character.region.as_list())
            elif "region" in table:
                del table["region"]
            if is_new:
                existing.append(table)

    # --- characters ---------------------------------------------------------

    def add_character(self, name: str) -> Character:
        name = self._checked_name(name)
        used = {character.hotkey for character in self.characters}
        hotkey = next((key for key in HOTKEYS if key not in used), "")
        character = Character(name, unique_folder(name, self._taken_folders()), hotkey)
        self.characters.append(character)
        return character

    def rename_character(self, character: Character, name: str, *, keep_folder: bool) -> None:
        """Rename a character; ``keep_folder`` leaves existing images where they are."""
        character.name = self._checked_name(name, ignore=character)
        if not keep_folder:
            character.folder = unique_folder(name, self._taken_folders(ignore=character))

    def remove_character(self, character: Character) -> None:
        """Forget a character. Its image folder is never touched."""
        self.characters = [item for item in self.characters if item is not character]

    def set_hotkey(self, character: Character, hotkey: str) -> None:
        """Assign a key, swapping with the character that already has it."""
        if hotkey and hotkey not in HOTKEYS:
            raise ProjectError(tr("character.hotkey_invalid"))
        for other in self.characters:
            if hotkey and other is not character and other.hotkey == hotkey:
                other.hotkey = character.hotkey
        character.hotkey = hotkey

    def _checked_name(self, name: str, ignore: Character | None = None) -> str:
        name = " ".join(unicodedata.normalize("NFC", name).split())
        if not name:
            raise ProjectError(tr("character.name_missing"))
        for other in self.characters:
            if other is not ignore and name_key(other.name) == name_key(name):
                raise ProjectError(tr("character.name_taken", name=other.name))
        return name

    def _taken_folders(self, ignore: Character | None = None) -> list[str]:
        folders = [item.folder for item in self.characters if item is not ignore]
        return [PROJECT_FILE, *folders]

    def folder_path(self, character: Character) -> Path:
        return self.root / character.folder

    def image_names(self, character: Character) -> list[str]:
        """List the images in a character's folder; empty when there is no folder."""
        try:
            with os.scandir(self.folder_path(character)) as entries:
                return [e.name for e in entries if _is_image(e)]
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as error:
            raise ProjectError(
                tr("error.folder_read", folder=character.folder, reason=error.strerror)
            ) from error

    # --- video path ---------------------------------------------------------

    def set_video(self, path: Path) -> None:
        """Remember the video, relative to the project when it lives inside it."""
        path = path.resolve()
        try:
            stored = path.relative_to(self.root).as_posix()
        except ValueError:
            stored = str(path)
        if stored != self.video.last_file:
            self.video = VideoState(stored, 0)

    def video_path(self) -> Path | None:
        """Return the remembered video path, whether or not it still exists."""
        stored = self.video.last_file
        if not stored:
            return None
        if PureWindowsPath(stored).is_absolute():
            return Path(stored)
        return self.root / stored


def _adopt_old_file(root: Path) -> None:
    """Rename the file of an older version, but leave another program's project.toml alone."""
    old, new = root / OLD_PROJECT_FILE, root / PROJECT_FILE
    if new.exists() or not old.is_file():
        return
    try:
        # Search the bytes, so that a file with a syntax error is recognised as well.
        if re.search(rb"^\[capture\]", old.read_bytes(), re.MULTILINE):
            old.rename(new)
    except OSError as error:
        raise ProjectError(tr("error.file_rename", file=old, reason=error.strerror)) from error


def _is_image(entry: os.DirEntry[str]) -> bool:
    return (
        not entry.name.startswith(".")
        and Path(entry.name).suffix.lower() in IMAGE_SUFFIXES
        and entry.is_file()
    )


class _Reader:
    """Typed access to TOML values with messages that name the faulty key."""

    def __init__(self, file: Path) -> None:
        self._file = file

    def error(self, key: str, problem: str) -> ProjectError:
        return ProjectError(tr("error.value", file=self._file, key=key, problem=problem))

    def table(self, document: Mapping[str, Any], key: str) -> Mapping[str, Any]:
        value = document.get(key, {})
        if not isinstance(value, Mapping):
            raise self.error(key, tr("problem.table", key=key))
        return value

    def _get(self, table: Mapping[str, Any], key: str, default: Any) -> Any:
        value = table.get(key.rpartition(".")[2], default)
        return value.unwrap() if hasattr(value, "unwrap") else value

    def text(self, table: Mapping[str, Any], key: str, default: str) -> str:
        value = self._get(table, key, default)
        if not isinstance(value, str):
            raise self.error(key, tr("problem.text"))
        return value

    def integer(
        self,
        table: Mapping[str, Any],
        key: str,
        default: int,
        low: int | None = None,
        high: int | None = None,
    ) -> int:
        value = self._get(table, key, default)
        if not isinstance(value, int) or isinstance(value, bool):
            raise self.error(key, tr("problem.integer"))
        if (low is not None and value < low) or (high is not None and value > high):
            raise self.error(key, tr("problem.range", low=low, high=high))
        return value

    def boolean(self, table: Mapping[str, Any], key: str, default: bool) -> bool:
        value = self._get(table, key, default)
        if not isinstance(value, bool):
            raise self.error(key, tr("problem.boolean"))
        return value

    def choice(
        self, table: Mapping[str, Any], key: str, choices: tuple[str, ...], default: str
    ) -> str:
        value = self._get(table, key, default)
        if value not in choices:
            allowed = tr("or").join(f'"{item}"' for item in choices)
            raise self.error(key, tr("problem.choice", choices=allowed))
        return value

    def region(self, table: Mapping[str, Any], key: str) -> Region | None:
        value = self._get(table, key, None)
        if value is None:
            return None
        valid = (
            isinstance(value, list)
            and len(value) == 4
            and all(isinstance(item, int) and not isinstance(item, bool) for item in value)
        )
        if not valid or min(value[:2]) < 0 or min(value[2:]) < 1:
            raise self.error(key, tr("problem.region"))
        return Region(*value)


def _read_text(file: Path) -> str:
    try:
        # Decoding bytes keeps the line endings; Notepad may add a byte order mark.
        return file.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ProjectError(tr("error.file_encoding", file=file)) from error
    except OSError as error:
        raise ProjectError(tr("error.file_read", file=file, reason=error.strerror)) from error


def _parse(text: str, file: Path) -> tomlkit.TOMLDocument:
    try:
        return tomlkit.parse(text)
    except TOMLKitError as error:
        raise ProjectError(tr("error.file_syntax", file=file, reason=error)) from error


def _check_version(document: Mapping[str, Any], file: Path) -> None:
    version = document.get("version", FORMAT_VERSION)
    if version != FORMAT_VERSION:
        raise ProjectError(
            tr("error.file_version", file=file, version=version, supported=FORMAT_VERSION)
        )


def _assign(table: MutableMapping[str, Any], key: str, value: Any, default: Any = None) -> None:
    """Set a value; one that is missing and equal to ``default`` stays missing."""
    # Leaving equal values alone keeps the user's own formatting.
    if table.get(key, default) != value:
        table[key] = value


def _subtable(document: MutableMapping[str, Any], key: str) -> MutableMapping[str, Any]:
    value = document.get(key)
    if value is None:
        document[key] = tomlkit.table()
    elif not isinstance(value, MutableMapping):
        raise ProjectError(
            tr("error.value", file=PROJECT_FILE, key=key, problem=tr("problem.table", key=key))
        )
    return document[key]


def _write_atomically(file: Path, text: str) -> None:
    temporary = file.with_name(f".{file.name}.{os.getpid()}.tmp")
    try:
        with open(temporary, "wb") as stream:
            stream.write(text.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, file)
    except OSError as error:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise ProjectError(tr("error.file_save", file=file, reason=error.strerror)) from error
