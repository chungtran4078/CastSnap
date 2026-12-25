import pytest

from castsnap.core.geometry import (
    Region,
    ViewRect,
    clamp_region,
    fit_rect,
    move_region,
    region_from_points,
    region_to_view,
    view_to_video,
)

HD = (1920, 1080)


def test_fit_rect_adds_bars_on_the_correct_side() -> None:
    assert fit_rect(16 / 9, 1600, 1000) == ViewRect(0, 50, 1600, 900)
    assert fit_rect(0.5, 1000, 800) == ViewRect(300, 0, 400, 800)
    assert fit_rect(16 / 9, 0, 100) == ViewRect(0, 0, 0, 0)


def test_view_to_video_skips_black_bars() -> None:
    view = fit_rect(16 / 9, 960, 640)  # 960x540 with 50 px bars above and below
    assert view_to_video(0, 50, view, HD) == (0, 0)
    assert view_to_video(480, 320, view, HD) == (960, 540)
    assert view_to_video(960, 590, view, HD) == HD
    assert view_to_video(-20, 10, view, HD) == (0, 0)


def test_non_square_pixels_scale_each_axis_separately() -> None:
    view = fit_rect(16 / 9, 1600, 900)
    assert view_to_video(800, 450, view, (720, 576)) == (360, 288)


def test_region_round_trip() -> None:
    view = fit_rect(16 / 9, 1000, 700)
    region = Region(320, 180, 1280, 720)
    shown = region_to_view(region, view, HD)
    start = view_to_video(shown.x, shown.y, view, HD)
    end = view_to_video(shown.x + shown.width, shown.y + shown.height, view, HD)
    assert region_from_points(end, start, HD) == region


def test_region_from_points_stays_inside_and_not_empty() -> None:
    assert region_from_points(HD, HD, HD) == Region(1919, 1079, 1, 1)
    assert region_from_points((0, 0), HD, HD) == Region(0, 0, 1920, 1080)


def test_move_region_stops_at_edges() -> None:
    region = Region(100, 100, 200, 200)
    assert move_region(region, -500, 50.4, HD) == Region(0, 150, 200, 200)
    assert move_region(region, 5000, 5000, HD) == Region(1720, 880, 200, 200)


@pytest.mark.parametrize(
    ("region", "expected"),
    [
        (Region(320, 180, 1280, 720), Region(320, 180, 960, 540)),
        (Region(0, 0, 100, 100), Region(0, 0, 100, 100)),
        (Region(1280, 0, 10, 10), None),
    ],
)
def test_clamp_region(region: Region, expected: Region | None) -> None:
    assert clamp_region(region, (1280, 720)) == expected
