# Moment of a Force — Vertical Short

A self-contained Python renderer for a 45-second vertical educational short
(1080×1920, 30 fps) about the moment of a force: perpendicular distance versus
resolving the force into components.

## Files

- `moment_of_force.py` — complete renderer. It uses Pillow and the Python
  standard library, and pipes raw rgb24 frames into ffmpeg.

## Requirements

- Python 3.10+
- Pillow built with Raqm support (Arabic shaping uses `direction="rtl"`)
- ffmpeg on `PATH`, or set `FFMPEG_BIN` to its full path
- Fonts at:
  - `/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf`
  - `/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf`

## Run

```bash
python moment_of_force.py output.mp4
```

The output is H.264, 1080×1920, 30 fps, 45 seconds, 1350 frames.

## Placeholder values

Edit `FORCE`, `DIST`, and `ANGLE` at the top of `moment_of_force.py`.
The final moment is never evaluated or shown, so the file has no worked answer.

## Layout

- Title band: y 360–540
- Figure band: y 620–1120
- Caption band: y 1180–1480
- The equation rail is drawn above every transition at full opacity.
- Arabic captions are right-aligned, limited to 900 px wide and two lines,
  and shrink to fit instead of clipping.
