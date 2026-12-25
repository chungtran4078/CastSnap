import unicodedata
from pathlib import Path

import pytest

from castsnap.core.naming import (
    MAX_NAME_BYTES,
    capture_stem,
    format_timestamp,
    parse_capture_time,
    sanitize_name,
    unique_folder,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Lan", "Lan"),
        ("Nguyễn Thị Ánh", "Nguyễn Thị Ánh"),
        (unicodedata.normalize("NFD", "Đường"), "Đường"),
        ('a<b>c:d"e/f\\g|h?i*j', "a_b_c_d_e_f_g_h_i_j"),
        ("Lan... ", "Lan"),
        ("  Lan", "Lan"),
        ("..", "_"),
        ("", "_"),
        ("a\tb\n", "a_b_"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("com1", "_com1"),
        ("LPT³", "_LPT³"),
        ("CONAN", "CONAN"),
    ],
)
def test_sanitize_name(raw: str, expected: str) -> None:
    assert sanitize_name(raw) == expected


def test_sanitize_is_stable_and_bounded() -> None:
    long_name = sanitize_name("ễ" * 300)
    assert len(long_name.encode()) <= MAX_NAME_BYTES
    assert sanitize_name(long_name) == long_name


def test_unique_folder_ignores_case_and_normalization() -> None:
    assert unique_folder("Lan", []) == "Lan"
    assert unique_folder("lan", ["Lan"]) == "lan_2"
    assert unique_folder("A/B", ["A_B", "a_b_2"]) == "A_B_3"
    assert unique_folder("Ánh", [unicodedata.normalize("NFD", "ánh")]) == "Ánh_2"


def test_format_timestamp() -> None:
    assert format_timestamp(754_200_000) == "00-12-34-200"
    assert format_timestamp(-5) == "00-00-00-000"
    assert format_timestamp(100 * 3_600_000_000) == "100-00-00-000"
    assert format_timestamp(1_999_999, ":", ".") == "00:00:01.999"


def test_capture_name_round_trip() -> None:
    video = Path("tập 01.mp4")
    stem = capture_stem(video, 754_200_000)
    assert stem == "tập 01_00-12-34-200"
    assert parse_capture_time(f"{stem}.png", video) == 754_200_000
    assert parse_capture_time(f"{stem}_2.jpg", video) == 754_200_000
    assert parse_capture_time(unicodedata.normalize("NFD", f"{stem}.png"), video) == 754_200_000


@pytest.mark.parametrize("name", ["tap012_00-00-01-000.png", "tap01.png", "tap01_00-00-01-000.txt"])
def test_other_files_are_not_captures(name: str) -> None:
    assert parse_capture_time(name, Path("tap01.mp4")) is None
