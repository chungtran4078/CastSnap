<p align="center">
  <img src="src/castsnap/assets/icon.svg" width="128" alt="CastSnap logo">
</p>

<h1 align="center">CastSnap</h1>

<p align="center">
  A desktop app that captures frames from any video and sorts them into one folder per character.
</p>

<p align="center">
  <img src="docs/screenshot.png" width="900" alt="CastSnap with a video open, a capture button for each of three characters, and colored marks on the timeline for the captured images">
</p>

## Run

You need [uv](https://docs.astral.sh/uv/). In this folder:

```bash
uv sync
uv run castsnap
```

## Use

1. Choose a project folder. A folder without a project gets a new one.
2. Open a video, enter the names of the characters, then press **Start**.
3. Press a character's button, or a key from 1 to 9, to save the frame on screen.

Each colored mark on the timeline is a captured image, with one row per character.

Capturing the same frame again for the same character does not save a duplicate. With a different capture area or another character, the image is saved.

| Key | Action |
| --- | --- |
| `1`-`9` | Capture for a character |
| `Space` | Play, pause |
| `,` `.` | Back, forward one frame |
| `←` `→` | Back, forward 5 seconds |
| `[` `]` | Play slower, faster |
| `M` | Mute, unmute |
| `Ctrl+Z` (`Cmd+Z`) | Move the last capture to the Trash |

**Offset** makes up for reaction time and only applies while the video is playing. A negative number takes a frame from before the key press. While the video is paused, the image is exactly the frame on screen.

## A capture area for each character

In the character list, press the crop icon, then drag on the video. A character with its own area is always captured with that area; the others use the common one. Press `Esc` when you are done drawing.

## Automatic capture

Under **Auto**, choose **Every frame** or **Interval** (for example every 500 ms). Then just press play: the app captures for every character whose auto capture icon is on. It stops when you pause and continues when you play again. Undo removes all the images of the last stretch of playback.

Capturing every frame takes a lot of disk space: full-frame PNG images of a 1080p video can reach several GB per minute. Use smaller capture areas or JPG to reduce this.

## Languages

English, Vietnamese, Russian, Japanese and Simplified Chinese. Change it in the top corner of the welcome screen or in the **Language** menu.

## Development

```bash
uv run pytest
uv run ruff check .
```

## Packaging

Run this on the system you are packaging for; the result is in `dist/`.

```bash
uv run pyinstaller --noconfirm castsnap.spec
```

GitHub Actions packages the app for macOS (Apple silicon and Intel), Windows (x64) and Linux (x64 and ARM64). To release, change the version number in `src/castsnap/__init__.py`, commit, then push a tag with the same number, for example for version 0.2.0:

```bash
git tag v0.2.0
```

```bash
git push origin v0.2.0
```

When the run is done, the release is a draft under Releases, so that you can check it before publishing.
