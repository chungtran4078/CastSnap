import os
from pathlib import Path

import pytest

from castsnap.core.errors import ProjectError
from castsnap.core.geometry import Region
from castsnap.core.project import PROJECT_FILE, Project

SAMPLE = """\
# my notes
version = 1

[capture]
mode = "region"                  # crop
region = [320, 180, 1280, 720]
format = "png"
offset_ms = -150                 # react faster
custom = "kept"

[video]
last_file = "tap01.mp4"
last_position_ms = 754200

[[characters]]
name = "Lan"       # lead
folder = "Lan"
hotkey = "1"

[[characters]]
name = "Minh"
folder = "Minh"
hotkey = "2"
"""


def write(root: Path, text: str) -> Path:
    file = root / PROJECT_FILE
    file.write_bytes(text.encode())
    return file


def test_new_project_is_created_and_reloaded(tmp_path: Path) -> None:
    project = Project.open(tmp_path)
    project.add_character("Lan")
    project.capture.mode = "region"
    project.capture.region = Region(1, 2, 3, 4)
    project.capture.offset_ms = -150
    project.save()

    loaded = Project.open(tmp_path)
    assert loaded.capture == project.capture
    assert loaded.characters == project.characters
    assert [entry.name for entry in tmp_path.iterdir()] == [PROJECT_FILE]


def test_saving_without_changes_keeps_the_file_identical(tmp_path: Path) -> None:
    file = write(tmp_path, SAMPLE.replace("\n", "\r\n"))
    before = file.read_bytes()
    Project.open(tmp_path).save()
    assert file.read_bytes() == before


def test_changes_keep_comments_and_unknown_keys(tmp_path: Path) -> None:
    file = write(tmp_path, SAMPLE)
    project = Project.open(tmp_path)
    project.capture.offset_ms = 0
    project.rename_character(project.characters[0], "Lan Anh", keep_folder=True)
    project.remove_character(project.characters[1])
    project.add_character("Hà")
    project.save()

    text = file.read_text("utf-8")
    for kept in ("# my notes", "# crop", "# react faster", "# lead", 'custom = "kept"'):
        assert kept in text
    loaded = Project.open(tmp_path)
    assert [(c.name, c.folder, c.hotkey) for c in loaded.characters] == [
        ("Lan Anh", "Lan", "1"),
        ("Hà", "Hà", "2"),
    ]


def test_comments_added_while_open_survive(tmp_path: Path) -> None:
    file = write(tmp_path, SAMPLE)
    project = Project.open(tmp_path)
    write(tmp_path, SAMPLE + "# added later\n")
    project.capture.offset_ms = 10
    project.save()
    assert "# added later" in file.read_text("utf-8")


def test_inline_empty_character_list_is_accepted(tmp_path: Path) -> None:
    write(tmp_path, "characters = []\n")
    project = Project.open(tmp_path)
    project.add_character("Lan")
    project.save()
    assert [c.name for c in Project.open(tmp_path).characters] == ["Lan"]


def test_broken_file_is_reported_and_never_overwritten(tmp_path: Path) -> None:
    file = write(tmp_path, "version = \n")
    with pytest.raises(ProjectError, match="cú pháp"):
        Project.open(tmp_path)
    assert file.read_text() == "version = \n"


def test_file_broken_while_open_is_not_overwritten(tmp_path: Path) -> None:
    file = write(tmp_path, SAMPLE)
    project = Project.open(tmp_path)
    write(tmp_path, "[capture\n")
    with pytest.raises(ProjectError):
        project.save()
    assert file.read_text() == "[capture\n"


def test_failed_replace_keeps_the_old_file(tmp_path: Path, monkeypatch) -> None:
    file = write(tmp_path, SAMPLE)
    project = Project.open(tmp_path)
    project.capture.format = "jpg"

    def fail(*_: object) -> None:
        raise PermissionError(13, "denied")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(ProjectError, match="Không lưu được"):
        project.save()
    assert file.read_text("utf-8") == SAMPLE
    assert [entry.name for entry in tmp_path.iterdir()] == [PROJECT_FILE]


@pytest.mark.parametrize(
    ("old", "new", "key"),
    [
        ('mode = "region"', 'mode = "zoom"', "capture.mode"),
        ("[320, 180, 1280, 720]", "[320, 180, 0, 720]", "capture.region"),
        ("offset_ms = -150", 'offset_ms = "fast"', "capture.offset_ms"),
        ('folder = "Minh"', 'folder = "lan"', "characters.folder"),
        ('folder = "Minh"', 'folder = "../Minh"', "characters.folder"),
        ('hotkey = "2"', 'hotkey = "1"', "characters.hotkey"),
        ("version = 1", "version = 2", "phiên bản 2"),
    ],
)
def test_invalid_values_name_the_key(tmp_path: Path, old: str, new: str, key: str) -> None:
    write(tmp_path, SAMPLE.replace(old, new))
    with pytest.raises(ProjectError, match=key):
        Project.open(tmp_path)


def test_character_rules(tmp_path: Path) -> None:
    project = Project.open(tmp_path)
    first = project.add_character("  Lan   Anh ")
    assert (first.name, first.folder, first.hotkey) == ("Lan Anh", "Lan Anh", "1")
    with pytest.raises(ProjectError):
        project.add_character("lan anh")
    with pytest.raises(ProjectError):
        project.add_character("   ")
    assert project.add_character("A/B").folder == "A_B"
    assert project.add_character("A?B").folder == "A_B_2"
    assert project.add_character("castsnap.toml").folder == "castsnap.toml_2"


def test_hotkeys_run_out_and_swap(tmp_path: Path) -> None:
    project = Project.open(tmp_path)
    people = [project.add_character(f"N{number}") for number in range(10)]
    assert people[9].hotkey == ""
    project.set_hotkey(people[9], "1")
    assert (people[0].hotkey, people[9].hotkey) == ("", "1")
    project.set_hotkey(people[1], "3")
    assert (people[1].hotkey, people[2].hotkey) == ("3", "2")


def test_removing_a_character_keeps_images(tmp_path: Path) -> None:
    project = Project.open(tmp_path)
    character = project.add_character("Lan")
    folder = project.folder_path(character)
    folder.mkdir()
    (folder / "a.png").write_bytes(b"x")
    (folder / "notes.txt").write_bytes(b"x")
    assert project.image_names(character) == ["a.png"]
    project.remove_character(character)
    project.save()
    assert (folder / "a.png").exists()


def test_video_path_is_relative_inside_the_project(tmp_path: Path) -> None:
    root = tmp_path / "project"
    (root / "videos").mkdir(parents=True)
    project = Project.open(root)

    project.set_video(root / "videos" / "tap01.mp4")
    assert project.video.last_file == "videos/tap01.mp4"
    assert project.video_path() == root.resolve() / "videos" / "tap01.mp4"

    project.video.last_position_ms = 5
    project.set_video(root / "videos" / "tap01.mp4")
    assert project.video.last_position_ms == 5

    outside = (tmp_path / "other.mp4").resolve()
    project.set_video(outside)
    assert project.video.last_file == str(outside)
    assert project.video_path() == outside
    assert project.video.last_position_ms == 0


def test_old_file_name_is_adopted(tmp_path: Path) -> None:
    project = Project.open(tmp_path)
    project.add_character("Lan")
    project.save()
    project.file.rename(tmp_path / "project.toml")
    assert [item.name for item in Project.open(tmp_path).characters] == ["Lan"]
    assert [item.name for item in tmp_path.iterdir()] == ["castsnap.toml"]


def test_project_toml_of_another_program_is_left_alone(tmp_path: Path) -> None:
    other = tmp_path / "project.toml"
    other.write_text('name = "Something else"\n')
    Project.open(tmp_path)
    assert other.read_text() == 'name = "Something else"\n'
    assert (tmp_path / "castsnap.toml").exists()


def test_own_region_and_automatic_capture_are_kept(tmp_path: Path) -> None:
    project = Project.open(tmp_path)
    project.capture.auto, project.capture.auto_interval_ms = "interval", 750
    lan, minh = project.add_character("Lan"), project.add_character("Minh")
    lan.region, minh.auto = Region(10, 20, 300, 200), False
    project.save()
    again = Project.open(tmp_path)
    assert (again.capture.auto, again.capture.auto_interval_ms) == ("interval", 750)
    assert [(item.region, item.auto) for item in again.characters] == [
        (Region(10, 20, 300, 200), True),
        (None, False),
    ]
    again.characters[0].region = None
    again.save()
    assert Project.open(tmp_path).characters[0].region is None


def test_files_without_the_new_settings_still_load(tmp_path: Path) -> None:
    (tmp_path / "castsnap.toml").write_text('version = 1\n[[characters]]\nname = "Lan"\n')
    project = Project.open(tmp_path)
    assert project.capture.auto == "off"
    assert project.characters[0].auto


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ('auto = "sometimes"', "capture.auto"),
        ("auto_interval_ms = 0", "capture.auto_interval_ms"),
    ],
)
def test_invalid_automatic_capture_is_reported(tmp_path: Path, line: str, key: str) -> None:
    (tmp_path / "castsnap.toml").write_text(f"version = 1\n[capture]\n{line}\n")
    with pytest.raises(ProjectError, match=key):
        Project.open(tmp_path)
