from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from castsnap.core.capture import Frame, FrameSweep, VideoSource, capture_time, crop, save_image
from castsnap.core.errors import CaptureError, VideoError
from castsnap.core.geometry import Region
from video_factory import make_video, marked_frame, read_index, set_rotation_90_cw

STEADY = [index * 40 for index in range(60)]
VARIABLE = [0, 33, 67, 100, 500, 517, 533, 900, 1000, 1100, 1500, 2000, 2033]


def index_at(source: VideoSource, time_us: int) -> int:
    return read_index(source.frame_at(time_us).pixels)


@pytest.mark.parametrize("time_ms", [0, 39, 40, 41, 399, 400, 1000, 1999, 2360, 99_000, -150])
def test_picks_last_frame_at_or_before_the_time(tmp_path: Path, time_ms: int) -> None:
    with VideoSource(make_video(tmp_path / "a.mp4", STEADY)) as source:
        frame = source.frame_at(time_ms * 1000)
    expected = min(59, max(0, time_ms) // 40)
    assert read_index(frame.pixels) == expected
    assert frame.time_us == expected * 40_000
    assert frame.size == (320, 180)


def test_variable_frame_rate(tmp_path: Path) -> None:
    with VideoSource(make_video(tmp_path / "vfr.mkv", VARIABLE)) as source:
        for index, time_ms in enumerate(VARIABLE):
            assert index_at(source, time_ms * 1000) == index
        assert index_at(source, 499_000) == 3
        assert index_at(source, 1_499_000) == 9


@pytest.mark.parametrize("name", ["late.mkv", "late.mp4", "late.ts"])
def test_start_time_other_than_zero(tmp_path: Path, name: str) -> None:
    options = {"codec": "libx264", "b_frames": 2} if name.endswith("ts") else {}
    if options and "libx264" not in av.codecs_available:
        pytest.skip("libx264 is not available")
    video = make_video(tmp_path / name, STEADY, start_ms=1500, **options)
    with VideoSource(video) as source:
        for index in (0, 1, 9, 10, 11, 35, 59):
            assert index_at(source, index * 40_000) == index
            assert index_at(source, index * 40_000 + 39_000) == index


def test_b_frames(tmp_path: Path) -> None:
    if "libx264" not in av.codecs_available:
        pytest.skip("libx264 is not available")
    video = make_video(tmp_path / "b.mp4", STEADY, codec="libx264", b_frames=3)
    with VideoSource(video) as source:
        assert [index_at(source, index * 40_000) for index in range(60)] == list(range(60))
        assert [source.step(index * 40_000, 1) for index in range(59)] == [
            index * 40_000 for index in range(1, 60)
        ]
        assert [source.step(index * 40_000, -1) for index in range(1, 60)] == [
            index * 40_000 for index in range(59)
        ]


def test_step_follows_real_timestamps(tmp_path: Path) -> None:
    with VideoSource(make_video(tmp_path / "vfr.mkv", VARIABLE)) as source:
        assert source.step(100_000, 1) == 500_000
        assert source.step(500_000, -1) == 100_000
        assert source.step(0, 4) == 500_000
        assert source.step(1_000_000, -1) == 900_000
        assert source.step(0, -1) == 0
        assert source.step(2_033_000, 3) == 2_033_000


def test_avi_without_pts(tmp_path: Path) -> None:
    video = make_video(tmp_path / "a.avi", STEADY)
    with VideoSource(video) as source:
        first = index_at(source, 0)
        assert index_at(source, 400_000) - first == 10
        assert source.step(400_000, 1) == 440_000


def test_rotation_metadata_is_applied(tmp_path: Path) -> None:
    video = make_video(tmp_path / "phone.mp4", STEADY)
    set_rotation_90_cw(video)
    with VideoSource(video) as source:
        frame = source.frame_at(5 * 40_000)
    assert frame.size == (180, 320)
    assert read_index(np.rot90(frame.pixels)) == 5


@pytest.mark.parametrize(
    ("size", "matrix"), [((1280, 720), "ITU709"), ((320, 240), "ITU601")], ids=["hd", "sd"]
)
def test_untagged_colours_use_the_matrix_players_use(
    tmp_path: Path, size: tuple[int, int], matrix: str
) -> None:
    colour = (200, 40, 60)
    path = tmp_path / "colour.mkv"
    with av.open(str(path), "w") as container:
        stream = container.add_stream("ffv1", rate=25)
        context = stream.codec_context
        context.width, context.height = size
        context.pix_fmt = "yuv420p"
        picture = np.full((size[1], size[0], 3), colour, dtype=np.uint8)
        frame = av.VideoFrame.from_ndarray(picture, format="rgb24")
        frame = frame.reformat(format="yuv420p", dst_colorspace=matrix)
        frame.colorspace, frame.color_range = 2, 0
        frame.pts, frame.time_base = 0, Fraction(1, 25)
        container.mux(stream.encode(frame))
        container.mux(stream.encode(None))
    with VideoSource(path) as source:
        pixel = source.frame_at(0).pixels[100, 100]
    assert np.abs(pixel.astype(int) - colour).max() <= 4


def test_unreadable_files_are_reported(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    with pytest.raises(VideoError, match=r"broken\.mp4"):
        VideoSource(broken)
    with pytest.raises(VideoError):
        VideoSource(tmp_path / "missing.mp4")


def test_crop() -> None:
    frame = Frame(0, marked_frame(1, 320, 180))
    assert crop(frame, Region(0, 0, 16, 16)).pixels.min() == 255
    assert crop(frame, Region(300, 100, 100, 100)).size == (20, 80)
    with pytest.raises(CaptureError):
        crop(frame, Region(320, 0, 5, 5))


@pytest.mark.parametrize("image_format", ["png", "jpg"])
def test_saving_never_overwrites(tmp_path: Path, image_format: str) -> None:
    folder = tmp_path / "Lan"
    saved = [
        save_image(marked_frame(index, 320, 180), folder, "tap01", image_format)
        for index in (3, 4, 5)
    ]
    assert all(created for _, created in saved)
    names = [path.name for path, _ in saved]
    assert names == [f"tap01{suffix}.{image_format}" for suffix in ("", "_2", "_3")]
    with Image.open(folder / names[0]) as image:
        assert image.size == (320, 180)
        assert read_index(np.asarray(image)) == 3


@pytest.mark.parametrize("image_format", ["png", "jpg"])
def test_an_identical_image_is_saved_once(tmp_path: Path, image_format: str) -> None:
    first, second = marked_frame(3, 320, 180), marked_frame(4, 320, 180)
    path, _ = save_image(first, tmp_path, "tap01", image_format)
    other, _ = save_image(second, tmp_path, "tap01", image_format)
    # Also found behind another image of the same name.
    assert save_image(first, tmp_path, "tap01", image_format) == (path, False)
    assert save_image(second, tmp_path, "tap01", image_format) == (other, False)
    assert len(list(tmp_path.iterdir())) == 2


def test_saving_reports_a_blocked_folder(tmp_path: Path) -> None:
    (tmp_path / "Lan").write_text("a file, not a folder")
    with pytest.raises(CaptureError, match="Lan"):
        save_image(marked_frame(0, 320, 180), tmp_path / "Lan", "x", "png")


def test_capture_time_is_never_negative() -> None:
    assert capture_time(500_000, -150) == 350_000
    assert capture_time(100_000, -150) == 0


def sweep(source: VideoSource, start_ms: int, interval_ms: int | None, *ends_ms: int | None):
    """Return the frame numbers picked up to each of ``ends_ms``."""
    walk = FrameSweep(source, start_ms * 1000, interval_ms and interval_ms * 1000)
    return [
        [read_index(frame.pixels) for frame in walk.until(None if end is None else end * 1000)]
        for end in ends_ms
    ]


@pytest.mark.parametrize("name", ["a.mp4", "a.mkv"])
def test_sweep_takes_every_frame_once(tmp_path: Path, name: str) -> None:
    with VideoSource(make_video(tmp_path / name, STEADY)) as source:
        assert sweep(source, 0, None, 0, 200, 200, 230, None) == [
            [0],
            [1, 2, 3, 4, 5],
            [],
            [],
            list(range(6, 60)),
        ]
        # Starting between two key frames.
        assert sweep(source, 520, None, 640) == [[13, 14, 15, 16]]


def test_sweep_takes_every_frame_of_a_variable_rate(tmp_path: Path) -> None:
    with VideoSource(make_video(tmp_path / "vfr.mkv", VARIABLE)) as source:
        assert sweep(source, 67, None, 533, None) == [[2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12]]


def test_sweep_at_an_interval_picks_the_frame_shown_at_each_tick(tmp_path: Path) -> None:
    with VideoSource(make_video(tmp_path / "a.mp4", STEADY)) as source:
        ticks = range(0, 2400, 500)
        assert sweep(source, 0, 500, None) == [[tick // 40 for tick in ticks]]
        # Ticks belong to the video: starting later meets the same frames.
        assert sweep(source, 510, 500, 1500, None) == [[25, 37], [50]]
        # An interval shorter than a frame is the same as every frame.
        assert sweep(source, 0, 10, 400) == [list(range(11))]


def test_sweep_does_not_repeat_a_long_frame(tmp_path: Path) -> None:
    with VideoSource(make_video(tmp_path / "vfr.mkv", VARIABLE)) as source:
        picked = sweep(source, 0, 100, None)[0]
    expected = [max(i for i, t in enumerate(VARIABLE) if t <= tick) for tick in range(0, 2034, 100)]
    assert picked == sorted(set(expected))


@pytest.mark.parametrize("name", ["late.mkv", "late.mp4"])
def test_sweep_when_time_starts_late(tmp_path: Path, name: str) -> None:
    with VideoSource(make_video(tmp_path / name, STEADY, start_ms=1500)) as source:
        assert sweep(source, 400, None, 520) == [[10, 11, 12, 13]]


def test_threads_never_save_the_same_image_twice(tmp_path: Path) -> None:
    pixels = marked_frame(3, 640, 360)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: save_image(pixels, tmp_path, "a", "png"), range(24)))
    assert sum(created for _, created in results) == 1
    assert len(list(tmp_path.iterdir())) == 1
