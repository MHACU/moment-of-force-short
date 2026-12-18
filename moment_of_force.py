#!/usr/bin/env python3
"""Vertical educational short: the moment of a force.

Renders 1080x1920 frames at 30 fps for 45 seconds and pipes raw rgb24
frames into ffmpeg.  Only Pillow and the Python standard library are used.

Usage:
    python moment_of_force.py [output.mp4]

The numbers below are placeholders.  Replace them with the values for the
lesson.  The final moment is never evaluated or shown, so the file does not
contain a worked answer.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

# ---------------------------------------------------------------------------
# 1. Fill-in values and output settings
# ---------------------------------------------------------------------------

FORCE = 36.0            # placeholder applied force magnitude (N)
DIST = 0.75             # placeholder perpendicular distance from the pivot (m)
ANGLE = 40.0            # placeholder angle between the force and the lever (deg)

FORCE_UNIT = "N"
LENGTH_UNIT = "m"
FORCE_DECIMALS = 1
DIST_DECIMALS = 2
LEVER_DECIMALS = 2
ANGLE_DECIMALS = 0

ANGLE_MIN = 15.0        # drawing limits that keep the diagram inside its band
ANGLE_MAX = 80.0

OUTPUT_PATH = "moment_of_force.mp4"
FFMPEG_BIN = os.environ.get("FFMPEG_BIN", "ffmpeg")

# The drawing needs the lever length only to label the arm.  It is derived
# from DIST and ANGLE so the placeholder diagram stays geometrically true.
if not (ANGLE_MIN <= ANGLE <= ANGLE_MAX):
    raise ValueError(f"ANGLE must be between {ANGLE_MIN:g} and {ANGLE_MAX:g} degrees.")
if FORCE < 0.0:
    raise ValueError("FORCE must be zero or positive.")
if DIST <= 0.0:
    raise ValueError("DIST must be positive.")

ANGLE_RAD = math.radians(ANGLE)
LEVER = DIST / math.sin(ANGLE_RAD)

VAL_F_FINAL = f"{FORCE:.{FORCE_DECIMALS}f} {FORCE_UNIT}"
VAL_D_FINAL = f"{DIST:.{DIST_DECIMALS}f} {LENGTH_UNIT}"
VAL_L_FINAL = f"{LEVER:.{LEVER_DECIMALS}f} {LENGTH_UNIT}"
VAL_THETA_FINAL = f"{ANGLE:.{ANGLE_DECIMALS}f}\u00b0"

# ---------------------------------------------------------------------------
# 2. Canvas, fonts, colours and hard layout
# ---------------------------------------------------------------------------

W, H = 1080, 1920
FPS = 30
DURATION = 45.0
TOTAL_FRAMES = int(round(FPS * DURATION))

ARABIC_FONT = "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"
LATIN_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# The three content bands.  Nothing in a band is drawn outside its y-range.
TITLE_BAND = (360, 540)
FIGURE_BAND = (620, 1120)
CAPTION_BAND = (1180, 1480)

# Title band interior.
TITLE_LEFT = 80
TITLE_RIGHT = 1000
TITLE_MAX_WIDTH = 920
TITLE_EYEBROW_Y = 370
TITLE_MAIN_Y = 402
TITLE_TAG_Y = 474
TITLE_EYEBROW_SIZE = 26
TITLE_SIZE_MAX = 64
TITLE_SIZE_MIN = 44
TITLE_TAG_SIZE = 34

# Figure band interior: equation rail first, then the drawing area.
RAIL_BOX = (80, 628, 1000, 774)
FIG_LEFT, FIG_RIGHT = 100, 990
FIG_TOP, FIG_BOTTOM = 792, 1108

# Caption band interior.
CAPTION_TOP, CAPTION_BOTTOM = CAPTION_BAND
CAPTION_RIGHT = 1000
CAPTION_MAX_WIDTH = 900
CAPTION_FONT_MAX = 68
CAPTION_FONT_MIN = 40
CAPTION_LINE_SPACING = 1.38
CAPTION_MAX_LINES = 2

BG_TOP = (7, 12, 22)          # #070C16
BG_BOTTOM = (14, 23, 40)      # #0E1728
GOLD = (201, 169, 97)         # #C9A961
GOLD_BRIGHT = (236, 207, 140)
TEAL = (79, 209, 197)         # #4FD1C5
RED = (224, 101, 90)          # #E0655A
WHITE = (242, 245, 250)       # #F2F5FA
MUTED = (143, 158, 181)
LOA_COLOR = (198, 208, 224)
PANEL = (10, 20, 36)
PANEL_EDGE = (38, 54, 78)

WIPE_DURATION = 0.70
WIPE_HALF = WIPE_DURATION / 2.0
WIPE_EDGE_WIDTH = 6
WIPE_GLOW = 18

# ---------------------------------------------------------------------------
# 3. Motion helpers
# ---------------------------------------------------------------------------


def clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if value < lo else hi if value > hi else value


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_cubic(t: float) -> float:
    t = clamp(t)
    return t * t * t


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t)
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def with_a(color: Tuple[int, int, int], alpha: float) -> Tuple[int, int, int, int]:
    return (color[0], color[1], color[2], int(round(255.0 * clamp(alpha))))


def count_text(
    t: float,
    target: float,
    start: float,
    duration: float,
    decimals: int,
    suffix: str,
) -> str:
    """Return a value that counts up to target with an ease-out curve."""
    p = ease_out_cubic(clamp((t - start) / duration))
    return f"{target * p:.{decimals}f}{suffix}"


# ---------------------------------------------------------------------------
# 4. Fonts, backgrounds and cached text layouts
# ---------------------------------------------------------------------------


@lru_cache(maxsize=None)
def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    """Load one of the two allowed fonts. Arabic always uses Raqm."""
    if kind == "arabic":
        if not features.check("raqm"):
            raise RuntimeError(
                "Pillow was built without Raqm. Install a Raqm-enabled Pillow "
                "so Arabic text can be shaped with direction='rtl'."
            )
        return ImageFont.truetype(
            ARABIC_FONT,
            size,
            layout_engine=ImageFont.Layout.RAQM,
        )
    if kind == "latin":
        return ImageFont.truetype(LATIN_FONT, size)
    raise ValueError(f"Unknown font kind: {kind!r}")


def check_fonts() -> None:
    for path in (ARABIC_FONT, LATIN_FONT):
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Required font not found: {path}")
    if not features.check("raqm"):
        raise RuntimeError(
            "Pillow was built without Raqm. Arabic text cannot be shaped correctly."
        )


@lru_cache(maxsize=1)
def make_background() -> Image.Image:
    """Static navy gradient with a faint 60 px grid and two soft glows."""
    base = Image.new("RGB", (W, H))
    put = ImageDraw.Draw(base)
    for y in range(H):
        f = y / (H - 1)
        colour = (
            int(round(lerp(BG_TOP[0], BG_BOTTOM[0], f))),
            int(round(lerp(BG_TOP[1], BG_BOTTOM[1], f))),
            int(round(lerp(BG_TOP[2], BG_BOTTOM[2], f))),
        )
        put.line((0, y, W, y), fill=colour)

    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for x in range(0, W + 1, 60):
        gd.line((x, 0, x, H), fill=(176, 198, 228, 12), width=1)
    for y in range(0, H + 1, 60):
        gd.line((0, y, W, y), fill=(176, 198, 228, 12), width=1)
    base = Image.alpha_composite(base.convert("RGBA"), grid).convert("RGB")

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((560, 610, 1210, 1260), fill=(201, 169, 97, 16))
    gd.ellipse((-170, 830, 460, 1460), fill=(79, 209, 197, 11))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    return Image.alpha_composite(base.convert("RGBA"), glow).convert("RGB")


@dataclass(frozen=True)
class CaptionLayout:
    font_size: int
    line_height: int
    top_y: int
    widths: Tuple[float, ...]


def fit_title_size(text: str, max_width: float = TITLE_MAX_WIDTH) -> int:
    for size in range(TITLE_SIZE_MAX, TITLE_SIZE_MIN - 1, -1):
        if font("latin", size).getlength(text) <= max_width:
            return size
    raise ValueError(f"Title does not fit on one line: {text!r}")


def layout_caption(lines: Sequence[str]) -> CaptionLayout:
    """Fit one or two right-aligned Arabic lines into the caption band."""
    if not (1 <= len(lines) <= CAPTION_MAX_LINES):
        raise ValueError("A caption must have one or two lines.")
    for size in range(CAPTION_FONT_MAX, CAPTION_FONT_MIN - 1, -1):
        face = font("arabic", size)
        widths = tuple(float(face.getlength(line, direction="rtl")) for line in lines)
        if max(widths) <= CAPTION_MAX_WIDTH:
            line_height = int(round(size * CAPTION_LINE_SPACING))
            block_height = line_height * len(lines)
            top_y = CAPTION_TOP + (CAPTION_BOTTOM - CAPTION_TOP - block_height) // 2
            return CaptionLayout(size, line_height, top_y, widths)
    raise ValueError(
        f"Caption does not fit in two lines at {CAPTION_MAX_WIDTH}px: {lines!r}"
    )


# ---------------------------------------------------------------------------
# 5. Geometry for the figure band
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Geometry:
    O: Tuple[float, float]       # pivot
    P: Tuple[float, float]       # point where the force is applied
    D: Tuple[float, float]       # foot of the perpendicular from O
    T: Tuple[float, float]       # tip of the force arrow
    H: Tuple[float, float]       # tip of the parallel component
    V: Tuple[float, float]       # tip of the perpendicular component
    back_end: Tuple[float, float]
    forward_end: Tuple[float, float]
    u: Tuple[float, float]       # unit vector along the force
    v: Tuple[float, float]       # unit vector from O to D
    arm_px: float
    force_px: float
    arc_radius: float
    theta_chip_center: Tuple[float, float]
    f_chip_center: Tuple[float, float]
    fpara_label_center: Tuple[float, float]
    l_chip_center: Tuple[float, float]


def build_geometry() -> Geometry:
    a = ANGLE_RAD
    u = (math.cos(a), math.sin(a))
    O = (240.0, 1012.0)
    arm_px = 430.0
    P = (O[0] + arm_px, O[1])

    # Foot of the perpendicular from O onto the line of action through P.
    back = arm_px * math.cos(a)
    D = (P[0] - back * u[0], P[1] - back * u[1])
    d_len = math.hypot(O[0] - D[0], O[1] - D[1])
    v = ((O[0] - D[0]) / d_len, (O[1] - D[1]) / d_len)

    force_px = min(170.0, (FIG_BOTTOM - 6.0 - P[1]) / u[1])
    force_px = max(force_px, 55.0)
    T = (P[0] + force_px * u[0], P[1] + force_px * u[1])
    H = (P[0] + force_px * math.cos(a), P[1])
    V = (P[0], P[1] + force_px * math.sin(a))

    # Extend the line of action a little past the foot and the arrow tip,
    # without leaving the figure drawing area.
    room_top = max(0.0, D[1] - (FIG_TOP + 4.0))
    extra_back = min(18.0, room_top / u[1])
    back_len = back + extra_back
    back_end = (P[0] - back_len * u[0], P[1] - back_len * u[1])
    extra_forward = min(12.0, max(0.0, (FIG_BOTTOM + 2.0) - T[1]) / u[1])
    forward_end = (T[0] + extra_forward * u[0], T[1] + extra_forward * u[1])

    # Angle label sits above the lever, between the arm and the line of action.
    arc_radius = 62.0
    label_radius = 132.0 if ANGLE < 28.0 else 120.0
    mid = math.radians(180.0 + ANGLE / 2.0)
    theta_chip_center = (
        P[0] + label_radius * math.cos(mid),
        # Keep the chip clear of the lever at small angles.
        min(P[1] + label_radius * math.sin(mid), P[1] - 27.0),
    )

    # Force readout sits above and to the right of the arrow.
    fx, fy = P[0] + u[0] * force_px * 0.80, P[1] + u[1] * force_px * 0.80
    f_chip_center = (
        fx + math.sin(a) * 42.0,
        fy - math.cos(a) * 42.0,
    )

    fpara_label_center = (
        P[0] + 0.55 * force_px * math.cos(a),
        P[1] - 32.0,
    )
    l_chip_center = (392.0, 946.0)

    return Geometry(
        O=O,
        P=P,
        D=D,
        T=T,
        H=H,
        V=V,
        back_end=back_end,
        forward_end=forward_end,
        u=u,
        v=v,
        arm_px=arm_px,
        force_px=force_px,
        arc_radius=arc_radius,
        theta_chip_center=theta_chip_center,
        f_chip_center=f_chip_center,
        fpara_label_center=fpara_label_center,
        l_chip_center=l_chip_center,
    )


GEOM = build_geometry()

# ---------------------------------------------------------------------------
# 6. Beat sheet
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BeatSpec:
    index: int
    duration: float
    eyebrow: str
    title: str
    arabic_tag: str
    caption: Tuple[str, ...]
    focus: str                 # plain | distance | line | two | perp | para | both
    starts: Dict[str, float]   # local entrance times for figure elements
    exits: Dict[str, Tuple[float, float]]  # local exit (start, duration)
    cap_start: float
    cap_dur: float
    title_exit: Optional[Tuple[float, float]]
    caption_exit: Optional[Tuple[float, float]]


BEATS: Tuple[BeatSpec, ...] = (
    BeatSpec(
        index=0,
        duration=5.50,
        eyebrow="BEAT 01 \u00b7 THE DEFINITION",
        title="Moment of a Force",
        arabic_tag="\u0639\u0632\u0645 \u0627\u0644\u0642\u0648\u0629",
        caption=(
            "\u0639\u0632\u0645 \u0627\u0644\u0642\u0648\u0629 \u064a\u0633\u0627\u0648\u064a \u0627\u0644\u0642\u0648\u0629",
            "\u0641\u064a \u0627\u0644\u0645\u0633\u0627\u0641\u0629 \u0627\u0644\u0639\u0645\u0648\u062f\u064a\u0629.",
        ),
        focus="plain",
        starts={
            "lever": 0.20, "pivot": 0.60, "force": 0.95,
            "l_chip": 1.20, "arc": 1.40, "f_chip": 1.45, "theta_chip": 1.65,
        },
        exits={"l_chip": (3.75, 0.35), "f_chip": (4.05, 0.35)},
        cap_start=0.95, cap_dur=1.75,
        title_exit=(4.95, 0.40), caption_exit=(4.90, 0.40),
    ),
    BeatSpec(
        index=1,
        duration=5.50,
        eyebrow="BEAT 02 \u00b7 THE MEASURE",
        title="Perpendicular Distance",
        arabic_tag="\u0627\u0644\u0645\u0633\u0627\u0641\u0629 \u0627\u0644\u0639\u0645\u0648\u062f\u064a\u0629",
        caption=(
            "\u0627\u0644\u0645\u0633\u0627\u0641\u0629 \u0627\u0644\u0639\u0645\u0648\u062f\u064a\u0629: \u0645\u0646 \u0627\u0644\u0645\u062d\u0648\u0631",
            "\u0625\u0644\u0649 \u062e\u0637 \u0639\u0645\u0644 \u0627\u0644\u0642\u0648\u0629.",
        ),
        focus="distance",
        starts={
            "loa": 0.15, "force": 0.50, "lever": 0.90, "dseg": 1.05,
            "pivot": 1.15, "dmark": 1.55, "d_chip": 1.60, "arc": 1.70,
            "f_chip": 1.85, "l_chip": 1.95, "theta_chip": 2.10,
        },
        exits={"f_chip": (3.85, 0.35), "l_chip": (4.15, 0.35)},
        cap_start=1.05, cap_dur=1.80,
        title_exit=(4.95, 0.40), caption_exit=(4.90, 0.40),
    ),
    BeatSpec(
        index=2,
        duration=5.75,
        eyebrow="BEAT 03 \u00b7 THE LINE",
        title="Line of Action",
        arabic_tag="\u062e\u0637 \u0639\u0645\u0644 \u0627\u0644\u0642\u0648\u0629",
        caption=(
            "\u062e\u0637 \u0639\u0645\u0644 \u0627\u0644\u0642\u0648\u0629 \u064a\u0645\u0631 \u0628\u0645\u062a\u062c\u0647 \u0627\u0644\u0642\u0648\u0629.",
            "\u0627\u0645\u062f\u062f\u0647 \u0644\u062a\u0631\u0649 \u0623\u0642\u0635\u0631 \u0645\u0633\u0627\u0641\u0629 \u0645\u0646 \u0627\u0644\u0645\u062d\u0648\u0631.",
        ),
        focus="line",
        starts={
            "loa": 0.12, "force": 0.70, "lever": 1.15, "pivot": 1.40,
            "dseg": 1.55, "dmark": 2.05, "arc": 2.00, "d_chip": 2.10,
            "f_chip": 2.15, "l_chip": 2.25, "theta_chip": 2.40,
        },
        exits={"f_chip": (4.35, 0.35), "l_chip": (4.55, 0.35)},
        cap_start=1.15, cap_dur=1.80,
        title_exit=(5.15, 0.40), caption_exit=(5.10, 0.40),
    ),
    BeatSpec(
        index=3,
        duration=5.50,
        eyebrow="BEAT 04 \u00b7 TWO ROADS",
        title="One Moment, Two Methods",
        arabic_tag="\u0637\u0631\u064a\u0642\u062a\u0627\u0646 \u0644\u0646\u0641\u0633 \u0627\u0644\u0639\u0632\u0645",
        caption=(
            "\u0644\u0644\u0639\u0632\u0645 \u0637\u0631\u064a\u0642\u062a\u0627\u0646: \u0645\u0633\u0627\u0641\u0629 \u0639\u0645\u0648\u062f\u064a\u0629\u060c",
            "\u0623\u0648 \u062a\u062d\u0644\u064a\u0644 \u0627\u0644\u0642\u0648\u0629 \u0625\u0644\u0649 \u0645\u0631\u0643\u0628\u062a\u064a\u0646.",
        ),
        focus="two",
        starts={
            "lever": 0.20, "pivot": 0.50, "force": 0.75, "loa": 1.00,
            "dseg": 1.20, "f_chip": 1.75, "dmark": 1.75, "arc": 1.95,
            "d_chip": 2.05, "theta_chip": 2.25, "tag_a": 2.55, "tag_b": 2.80,
        },
        exits={
            "f_chip": (4.60, 0.35), "tag_a": (4.70, 0.35),
            "tag_b": (4.80, 0.35), "theta_chip": (4.82, 0.35),
        },
        cap_start=1.10, cap_dur=1.80,
        title_exit=(4.95, 0.40), caption_exit=(4.90, 0.40),
    ),
    BeatSpec(
        index=4,
        duration=5.75,
        eyebrow="BEAT 05 \u00b7 RESOLVE THE FORCE",
        title="The Normal Component",
        arabic_tag="\u0627\u0644\u0645\u0631\u0643\u0628\u0629 \u0627\u0644\u0639\u0645\u0648\u062f\u064a\u0629",
        caption=(
            "\u0627\u0644\u0645\u0631\u0643\u0628\u0629 \u0627\u0644\u0639\u0645\u0648\u062f\u064a\u0629 \u0639\u0644\u0649 \u0627\u0644\u0630\u0631\u0627\u0639",
            "\u0647\u064a \u0627\u0644\u062a\u064a \u062a\u0635\u0646\u0639 \u0627\u0644\u0639\u0632\u0645.",
        ),
        focus="perp",
        starts={
            "lever": 0.20, "pivot": 0.50, "force": 0.65,
            "comp_perp": 0.98, "comp_para": 1.28, "fperp_label": 1.55,
            "guides": 1.60, "dseg": 1.75, "arc": 1.85,
            "l_chip": 2.05, "loa": 2.10, "fpara_label": 2.15,
            "dmark": 2.20, "d_chip": 2.30, "theta_chip": 2.35,
            "moment": 2.55,
        },
        exits={
            "fpara_label": (4.55, 0.35), "l_chip": (4.85, 0.35),
            "d_chip": (4.85, 0.35),
        },
        cap_start=1.15, cap_dur=1.75,
        title_exit=(5.15, 0.40), caption_exit=(5.10, 0.40),
    ),
    BeatSpec(
        index=5,
        duration=5.75,
        eyebrow="BEAT 06 \u00b7 RESOLVE THE FORCE",
        title="The Parallel Component",
        arabic_tag="\u0627\u0644\u0645\u0631\u0643\u0628\u0629 \u0627\u0644\u0645\u0648\u0627\u0632\u064a\u0629",
        caption=(
            "\u0627\u0644\u0645\u0631\u0643\u0628\u0629 \u0627\u0644\u0645\u0648\u0627\u0632\u064a\u0629 \u0644\u0644\u0630\u0631\u0627\u0639",
            "\u062a\u0645\u0631 \u0628\u0627\u0644\u0645\u062d\u0648\u0631\u060c \u0641\u0644\u0627 \u062a\u0635\u0646\u0639 \u0639\u0632\u0645\u0627\u064b.",
        ),
        focus="para",
        starts={
            "lever": 0.15, "pivot": 0.45, "comp_para": 0.65,
            "comp_perp": 0.95, "force": 1.20, "fpara_label": 1.50,
            "guides": 1.60, "arc": 1.85, "dseg": 1.90, "loa": 2.05,
            "l_chip": 2.15, "fperp_label": 2.25, "theta_chip": 2.30,
            "dmark": 2.40, "d_chip": 2.45,
        },
        exits={
            "fperp_label": (4.55, 0.35), "l_chip": (4.88, 0.35),
            "d_chip": (4.88, 0.35),
        },
        cap_start=1.20, cap_dur=1.80,
        title_exit=(5.15, 0.40), caption_exit=(5.10, 0.40),
    ),
    BeatSpec(
        index=6,
        duration=5.75,
        eyebrow="BEAT 07 \u00b7 CONNECT THE VIEWS",
        title="Same Moment, Same Result",
        arabic_tag="\u0627\u0644\u0646\u062a\u064a\u062c\u0629 \u0646\u0641\u0633\u0647\u0627",
        caption=(
            "\u0646\u0636\u0631\u0628 \u0627\u0644\u0642\u0648\u0629 \u0641\u064a \u062c\u064a\u0628 \u0627\u0644\u0632\u0627\u0648\u064a\u0629\u060c",
            "\u062b\u0645 \u0646\u0636\u0631\u0628 \u0641\u064a \u0637\u0648\u0644 \u0627\u0644\u0630\u0631\u0627\u0639.",
        ),
        focus="both",
        starts={
            "force": 0.18, "lever": 0.55, "pivot": 0.85, "dseg": 0.95,
            "comp_perp": 1.35, "dmark": 1.40, "comp_para": 1.60,
            "loa": 1.65, "guides": 1.85, "fperp_label": 1.90,
            "fpara_label": 2.05, "arc": 2.10, "d_chip": 2.15,
            "l_chip": 2.30, "theta_chip": 2.45, "moment": 2.60,
            "rings": 3.05,
        },
        exits={"fpara_label": (4.80, 0.35)},
        cap_start=1.25, cap_dur=1.85,
        title_exit=(5.15, 0.40), caption_exit=(5.10, 0.40),
    ),
    BeatSpec(
        index=7,
        duration=5.50,
        eyebrow="BEAT 08 \u00b7 YOUR TURN",
        title="Pick the Easier Method",
        arabic_tag="\u0627\u062e\u062a\u0631 \u0627\u0644\u0637\u0631\u064a\u0642\u0629",
        caption=(
            "\u0645\u0633\u0627\u0641\u0629 \u0639\u0645\u0648\u062f\u064a\u0629 \u062c\u0627\u0647\u0632\u0629\u061f \u0627\u0633\u062a\u062e\u062f\u0645\u0647\u0627.",
            "\u0642\u0648\u0629 \u0641\u0642\u0637\u061f \u062d\u0644\u0644\u0647\u0627 \u0625\u0644\u0649 \u0645\u0631\u0643\u0628\u062a\u064a\u0646.",
        ),
        focus="both",
        starts={
            "dseg": 0.20, "comp_perp": 0.50, "lever": 0.85, "force": 1.05,
            "comp_para": 1.20, "loa": 1.40, "guides": 1.45, "pivot": 1.55,
            "dmark": 1.95, "l_chip": 2.05, "arc": 2.10, "d_chip": 2.20,
            "fperp_label": 2.25, "theta_chip": 2.40,
            "fpara_label": 2.45, "tag_a": 2.80, "tag_b": 3.00, "rings": 3.25,
        },
        exits={},
        cap_start=1.30, cap_dur=1.85,
        title_exit=None, caption_exit=None,
    ),
)

if len(BEATS) != 8:
    raise AssertionError("The film must have exactly eight beats.")

BEAT_STARTS: List[float] = []
_cursor = 0.0
for _beat in BEATS:
    BEAT_STARTS.append(_cursor)
    _cursor += _beat.duration
if abs(_cursor - DURATION) > 1e-9:
    raise AssertionError(f"Beat durations sum to {_cursor}, expected {DURATION}.")
BEAT_ENDS = [start + beat.duration for start, beat in zip(BEAT_STARTS, BEATS)]

# Cached layout data, filled by prepare_layouts().
CAPTION_LAYOUTS: List[CaptionLayout] = []
TITLE_SIZES: List[int] = []
_PREPARED = False


def prepare_layouts() -> None:
    global _PREPARED
    if _PREPARED:
        return
    check_fonts()
    CAPTION_LAYOUTS.clear()
    TITLE_SIZES.clear()
    for beat in BEATS:
        TITLE_SIZES.append(fit_title_size(beat.title))
        CAPTION_LAYOUTS.append(layout_caption(beat.caption))
    _PREPARED = True


def ensure_prepared() -> None:
    if not _PREPARED:
        prepare_layouts()


# ---------------------------------------------------------------------------
# 7. Primitives
# ---------------------------------------------------------------------------


def draw_polyline(
    draw: ImageDraw.ImageDraw,
    points: Sequence[Tuple[float, float]],
    colour: Tuple[int, int, int, int],
    width: int,
) -> None:
    if len(points) >= 2:
        draw.line(list(points), fill=colour, width=width, joint="curve")


def draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    colour: Tuple[int, int, int, int],
    width: int,
    dash: float,
    gap: float,
    progress: float,
) -> None:
    if progress <= 0.0:
        return
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    total = math.hypot(dx, dy)
    if total < 1.0:
        return
    ux, uy = dx / total, dy / total
    limit = total * clamp(progress)
    pos = 0.0
    while pos < limit - 0.01:
        end = min(pos + dash, limit)
        draw.line(
            (
                (p0[0] + ux * pos, p0[1] + uy * pos),
                (p0[0] + ux * end, p0[1] + uy * end),
            ),
            fill=colour,
            width=width,
        )
        pos += dash + gap


def arrowhead(
    draw: ImageDraw.ImageDraw,
    tip: Tuple[float, float],
    direction: Tuple[float, float],
    length: float,
    width: float,
    colour: Tuple[int, int, int, int],
) -> None:
    ux, uy = direction
    bx, by = tip[0] - ux * length, tip[1] - uy * length
    px, py = -uy, ux
    draw.polygon(
        (
            (tip[0], tip[1]),
            (bx + px * width / 2.0, by + py * width / 2.0),
            (bx - px * width / 2.0, by - py * width / 2.0),
        ),
        fill=colour,
    )


def draw_arrow(
    draw: ImageDraw.ImageDraw,
    start: Tuple[float, float],
    end: Tuple[float, float],
    colour: Tuple[int, int, int, int],
    width: int,
    progress: float,
    head_len: float = 28.0,
    head_width: float = 24.0,
) -> None:
    """Draw a straight arrow that grows from start to end."""
    p = clamp(progress)
    if p <= 0.0:
        return
    dx, dy = end[0] - start[0], end[1] - start[1]
    total = math.hypot(dx, dy)
    if total < 1.0:
        return
    ux, uy = dx / total, dy / total
    length_now = total * p
    hl = min(head_len, length_now * 0.55)
    hw = head_width * (hl / head_len) if head_len else head_width
    tip = (start[0] + ux * length_now, start[1] + uy * length_now)
    base = (tip[0] - ux * hl, tip[1] - uy * hl)

    if length_now > hl + 1.0:
        draw.line((start, base), fill=colour, width=width)
        r = width / 2.0
        draw.ellipse((start[0] - r, start[1] - r, start[0] + r, start[1] + r), fill=colour)
    draw.polygon(
        (
            (tip[0], tip[1]),
            (base[0] - uy * hw / 2.0, base[1] + ux * hw / 2.0),
            (base[0] + uy * hw / 2.0, base[1] - ux * hw / 2.0),
        ),
        fill=colour,
    )


def draw_arc(
    draw: ImageDraw.ImageDraw,
    center: Tuple[float, float],
    radius: float,
    start_deg: float,
    end_deg: float,
    colour: Tuple[int, int, int, int],
    width: int,
    progress: float,
) -> None:
    """Draw an arc clockwise (screen angles) with round ends."""
    p = clamp(progress)
    if p <= 0.0:
        return
    sweep = (end_deg - start_deg) * p
    count = max(3, int(abs(sweep) / 4.0) + 2)
    points = []
    for i in range(count + 1):
        ang = math.radians(start_deg + sweep * i / count)
        points.append((center[0] + radius * math.cos(ang), center[1] + radius * math.sin(ang)))
    draw.line(points, fill=colour, width=width, joint="curve")
    r = width / 2.0
    for px, py in (points[0], points[-1]):
        draw.ellipse((px - r, py - r, px + r, py + r), fill=colour)


def draw_arc_arrow(
    draw: ImageDraw.ImageDraw,
    center: Tuple[float, float],
    radius: float,
    start_deg: float,
    end_deg: float,
    colour: Tuple[int, int, int, int],
    width: int,
    progress: float,
    head_len: float = 14.0,
    head_width: float = 13.0,
) -> None:
    """Draw an arc that grows clockwise and ends in an arrowhead."""
    p = clamp(progress)
    if p <= 0.0:
        return
    sweep = (end_deg - start_deg) * p
    count = max(4, int(abs(sweep) / 4.0) + 2)
    points = []
    for i in range(count + 1):
        ang = math.radians(start_deg + sweep * i / count)
        points.append((center[0] + radius * math.cos(ang), center[1] + radius * math.sin(ang)))
    draw.line(points, fill=colour, width=width, joint="curve")
    r = width / 2.0
    draw.ellipse(
        (points[0][0] - r, points[0][1] - r, points[0][0] + r, points[0][1] + r),
        fill=colour,
    )
    ang = math.radians(start_deg + sweep)
    tangent = (-math.sin(ang), math.cos(ang))
    arrowhead(draw, points[-1], tangent, head_len, head_width, colour)


def rounded_box(
    draw: ImageDraw.ImageDraw,
    box: Tuple[float, float, float, float],
    radius: float,
    fill: Optional[Tuple[int, int, int, int]],
    outline: Optional[Tuple[int, int, int, int]] = None,
    width: int = 1,
) -> None:
    draw.rounded_rectangle(
        (round(box[0]), round(box[1]), round(box[2]), round(box[3])),
        radius=radius,
        fill=fill,
        outline=outline,
        width=width,
    )


# ---------------------------------------------------------------------------
# 8. Figure-band drawing
# ---------------------------------------------------------------------------

D_LEVER = 0.65
D_PIVOT = 0.45
D_FORCE = 0.60
D_LOA = 0.70
D_DSEG = 0.65
D_DMARK = 0.40
D_ARC = 0.50
D_CPERP = 0.58
D_CPARA = 0.55
D_GUIDES = 0.50
D_MOMENT = 0.65
D_CHIP = 0.55
D_LABEL = 0.45
D_TAG = 0.55
D_RING = 0.55
COUNT_DUR = 0.85


def exit_progress(beat: BeatSpec, key: str, t: float) -> float:
    item = beat.exits.get(key)
    if item is None:
        return 0.0
    start, duration = item
    return ease_in_cubic(clamp((t - start) / duration))


def element_enter(beat: BeatSpec, key: str, t: float, duration: float) -> float:
    start = beat.starts.get(key)
    if start is None:
        return 0.0
    return ease_out_cubic(clamp((t - start) / duration))


def readout_size(symbol: str, final_value: str) -> Tuple[int, int]:
    sym = font("latin", 30)
    val = font("latin", 27)
    pad, gap = 16, 11
    width = 2 * pad + sym.getlength(symbol) + gap + val.getlength(final_value)
    return int(math.ceil(width)), 44


def readout_box(
    center: Tuple[float, float], symbol: str, final_value: str
) -> Tuple[float, float, float, float]:
    width, height = readout_size(symbol, final_value)
    return (
        center[0] - width / 2.0, center[1] - height / 2.0,
        center[0] + width / 2.0, center[1] + height / 2.0,
    )


def boxes_overlap(
    a: Tuple[float, float, float, float],
    b: Tuple[float, float, float, float],
    margin: float = 0.0,
) -> bool:
    return not (
        a[2] + margin <= b[0] or b[2] + margin <= a[0]
        or a[3] + margin <= b[1] or b[3] + margin <= a[1]
    )


def place_d_chip(
    mid: Tuple[float, float],
    starts: Dict[str, float],
) -> Tuple[float, float]:
    """Pick a spot for the d-perp readout that avoids the other readouts."""
    dw, dh = readout_size("d\u22a5", VAL_D_FINAL)
    right = mid[0] - 12.0
    left = max(float(FIG_LEFT), right - dw)
    cx = left + dw / 2.0
    cy = max(FIG_TOP + dh / 2.0 + 6.0, mid[1] - 44.0)
    desired = (cx - dw / 2.0, cy - dh / 2.0, cx + dw / 2.0, cy + dh / 2.0)

    blockers: List[Tuple[float, float, float, float]] = []
    l_box: Optional[Tuple[float, float, float, float]] = None
    theta_left = float("inf")
    if "l_chip" in starts:
        l_box = readout_box(GEOM.l_chip_center, "L", VAL_L_FINAL)
        blockers.append(l_box)
    if "theta_chip" in starts:
        t_box = readout_box(GEOM.theta_chip_center, "\u03b8", VAL_THETA_FINAL)
        blockers.append(t_box)
        theta_left = t_box[0]
    if "f_chip" in starts:
        blockers.append(readout_box(GEOM.f_chip_center, "F", VAL_F_FINAL))

    if not any(boxes_overlap(desired, b, 6.0) for b in blockers):
        return cx, cy

    candidates: List[Tuple[float, float]] = []
    if l_box is not None:
        # Above the lever-length chip, but never under the route tags.
        above_cx = min(mid[0], theta_left - 12.0 - dw / 2.0)
        above_cx = max(float(FIG_LEFT) + dw / 2.0, min(above_cx, float(FIG_RIGHT) - dw / 2.0))
        candidates.append((above_cx, l_box[1] - 10.0 - dh / 2.0))
        # Left of the lever-length chip, if there is room.
        left_cx = l_box[0] - 10.0 - dw / 2.0
        if left_cx - dw / 2.0 >= FIG_LEFT:
            candidates.append((left_cx, cy))
    candidates.append((float(FIG_LEFT) + dw / 2.0, min(cy, float(FIG_TOP) + dh / 2.0 + 8.0)))
    candidates.append((cx, cy))

    for cand_cx, cand_cy in candidates:
        box = (cand_cx - dw / 2.0, cand_cy - dh / 2.0, cand_cx + dw / 2.0, cand_cy + dh / 2.0)
        inside = (
            box[0] >= FIG_LEFT - 0.5 and box[2] <= FIG_RIGHT + 0.5
            and box[1] >= FIG_TOP - 0.5 and box[3] <= FIG_BOTTOM + 0.5
        )
        if inside and not any(boxes_overlap(box, b, 6.0) for b in blockers):
            return cand_cx, cand_cy
    return candidates[0]


def symbol_tag_size(text: str) -> Tuple[int, int]:
    face = font("latin", 28)
    return int(math.ceil(face.getlength(text) + 26)), 40


def draw_readout(
    draw: ImageDraw.ImageDraw,
    center: Tuple[float, float],
    symbol: str,
    value_text: str,
    final_value: str,
    symbol_colour: Tuple[int, int, int],
    alpha: float,
) -> Tuple[float, float, float, float]:
    """A compact symbol + value pill.  Width uses final_value so it never jitters."""
    width, height = readout_size(symbol, final_value)
    cx, cy = center
    x0, y0 = round(cx - width / 2.0), round(cy - height / 2.0)
    box = (float(x0), float(y0), float(x0 + width), float(y0 + height))
    if alpha <= 0.01:
        return box
    rounded_box(
        draw, box, 14,
        fill=with_a(PANEL, 0.93 * alpha),
        outline=with_a(symbol_colour, 0.62 * alpha),
        width=2,
    )
    sym_font = font("latin", 30)
    val_font = font("latin", 27)
    pad, gap = 16, 11
    sym_w = sym_font.getlength(symbol)
    mid_y = y0 + height / 2.0 - 1.0
    draw.text((x0 + pad, mid_y), symbol, font=sym_font, fill=with_a(symbol_colour, alpha), anchor="lm")
    draw.text((x0 + pad + sym_w + gap, mid_y), value_text, font=val_font, fill=with_a(WHITE, alpha), anchor="lm")
    return box


def draw_symbol_tag(
    draw: ImageDraw.ImageDraw,
    center: Tuple[float, float],
    text: str,
    colour: Tuple[int, int, int],
    alpha: float,
) -> Tuple[float, float, float, float]:
    width, height = symbol_tag_size(text)
    cx, cy = center
    x0, y0 = round(cx - width / 2.0), round(cy - height / 2.0)
    box = (float(x0), float(y0), float(x0 + width), float(y0 + height))
    if alpha <= 0.01:
        return box
    rounded_box(
        draw, box, 13,
        fill=with_a(PANEL, 0.93 * alpha),
        outline=with_a(colour, 0.70 * alpha),
        width=2,
    )
    draw.text(
        (cx, cy - 1.0), text, font=font("latin", 28),
        fill=with_a(colour, alpha), anchor="mm",
    )
    return box


def draw_route_tag(
    draw: ImageDraw.ImageDraw,
    right_x: float,
    center_y: float,
    number: str,
    text: str,
    colour: Tuple[int, int, int],
    alpha: float,
    dx: float = 0.0,
) -> None:
    if alpha <= 0.01:
        return
    num_font = font("latin", 21)
    text_font = font("latin", 21)
    pad_l, pad_r, gap, height = 18, 18, 12, 42
    num_w = num_font.getlength(number)
    text_w = text_font.getlength(text)
    width = pad_l + num_w + gap + text_w + pad_r
    x0 = right_x - width + dx
    y0 = center_y - height / 2.0
    box = (x0, y0, x0 + width, y0 + height)
    rounded_box(
        draw, box, 14,
        fill=with_a(PANEL, 0.93 * alpha),
        outline=with_a(colour, 0.70 * alpha),
        width=2,
    )
    # A slim accent bar on the left edge.
    rounded_box(
        draw, (x0 + 7, y0 + 9, x0 + 11, y0 + height - 9), 2,
        fill=with_a(colour, alpha),
    )
    mid_y = y0 + height / 2.0 - 1.0
    draw.text((x0 + pad_l, mid_y), number, font=num_font, fill=with_a(colour, alpha), anchor="lm")
    draw.text(
        (x0 + pad_l + num_w + gap, mid_y), text, font=text_font,
        fill=with_a(WHITE, alpha), anchor="lm",
    )


def draw_highlight(
    draw: ImageDraw.ImageDraw,
    box: Tuple[float, float, float, float],
    colour: Tuple[int, int, int],
    alpha: float,
    margin: float = 6.0,
) -> None:
    if alpha <= 0.01:
        return
    rounded_box(
        draw,
        (box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin),
        19,
        fill=None,
        outline=with_a(colour, alpha),
        width=3,
    )


def draw_figure(draw: ImageDraw.ImageDraw, beat: BeatSpec, t: float) -> None:
    g = GEOM
    starts = beat.starts
    focus = beat.focus
    O, P, D, T, H, V = g.O, g.P, g.D, g.T, g.H, g.V

    def p(key: str, duration: float) -> float:
        return element_enter(beat, key, t, duration)

    # 1. Line of action: dashed extension behind the arrow, through D and past it.
    p_loa = p("loa", D_LOA)
    if p_loa > 0.0:
        loa_colour = with_a(LOA_COLOR, 0.80)
        draw_dashed_line(draw, P, g.back_end, loa_colour, 3, 12.0, 9.0, p_loa)
        draw_dashed_line(draw, P, g.forward_end, loa_colour, 3, 12.0, 9.0, p_loa)

    # 2. Component arc guides sit behind the arrows.
    p_guides = p("guides", D_GUIDES)
    if p_guides > 0.0:
        guide_colour = with_a(TEAL, 0.55)
        draw_dashed_line(draw, H, T, guide_colour, 2, 8.0, 7.0, p_guides)
        draw_dashed_line(draw, V, T, guide_colour, 2, 8.0, 7.0, p_guides)

    # 3. Lever arm.
    p_lev = p("lever", D_LEVER)
    if p_lev > 0.0:
        end = (lerp(O[0], P[0], p_lev), lerp(O[1], P[1], p_lev))
        draw.line((O, end), fill=(70, 61, 42, 255), width=13)
        draw.line((O, end), fill=with_a(GOLD, 1.0), width=9)
        draw.line(
            ((O[0] + 8, O[1] - 2), (max(O[0] + 8, end[0] - 8), end[1] - 2)),
            fill=with_a(GOLD_BRIGHT, 0.55), width=2,
        )
        for cx, cy in (O, end):
            draw.ellipse((cx - 4.5, cy - 4.5, cx + 4.5, cy + 4.5), fill=with_a(GOLD, 1.0))

    # 4. Pivot ring and pin.
    p_piv = p("pivot", D_PIVOT)
    if p_piv > 0.0:
        r = 15.0 * p_piv
        draw.ellipse(
            (O[0] - r, O[1] - r, O[0] + r, O[1] + r),
            fill=with_a(PANEL, 1.0), outline=with_a(GOLD, 1.0), width=4,
        )
        ir = 5.0 * p_piv
        draw.ellipse((O[0] - ir, O[1] - ir, O[0] + ir, O[1] + ir), fill=with_a(WHITE, 1.0))

    # 5. Perpendicular distance from O to D.
    p_d = p("dseg", D_DSEG)
    if p_d > 0.0:
        end = (lerp(O[0], D[0], p_d), lerp(O[1], D[1], p_d))
        draw.line((O, end), fill=with_a(GOLD_BRIGHT, 0.20), width=13)
        draw.line((O, end), fill=with_a(GOLD_BRIGHT, 1.0), width=5)
        for cx, cy in (O, end):
            draw.ellipse((cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5), fill=with_a(GOLD_BRIGHT, 1.0))

    # 6. Foot D, right-angle marker.
    p_mark = p("dmark", D_DMARK)
    if p_mark > 0.0:
        size = 15.0 * p_mark
        a_pt = (D[0] + g.v[0] * size, D[1] + g.v[1] * size)
        c_pt = (D[0] + g.v[0] * size + g.u[0] * size, D[1] + g.v[1] * size + g.u[1] * size)
        b_pt = (D[0] + g.u[0] * size, D[1] + g.u[1] * size)
        draw_polyline(draw, (a_pt, c_pt, b_pt), with_a(GOLD_BRIGHT, 0.95), 3)
        r = 7.5 * p_mark
        draw.ellipse(
            (D[0] - r, D[1] - r, D[0] + r, D[1] + r),
            fill=with_a(PANEL, 1.0), outline=with_a(GOLD_BRIGHT, 1.0), width=3,
        )
        ir = 2.5 * p_mark
        draw.ellipse((D[0] - ir, D[1] - ir, D[0] + ir, D[1] + ir), fill=with_a(GOLD_BRIGHT, 1.0))

    # 7. Resolved components.  The beat focus makes one component bright.
    if focus == "para":
        perp_focus, para_focus = 0.36, 1.0
    elif focus in ("perp", "both"):
        perp_focus, para_focus = 1.0, 0.62
    else:
        perp_focus, para_focus = 1.0, 1.0

    p_para = p("comp_para", D_CPARA)
    if p_para > 0.0 and "comp_para" in starts:
        ex = exit_progress(beat, "comp_para", t)
        a_para = p_para * (1.0 - ex) * para_focus
        if a_para > 0.01:
            if para_focus > 0.8:
                draw_arrow(draw, P, H, with_a(TEAL, 0.16 * a_para), 17, p_para, 25, 25)
            draw_arrow(
                draw, P, H, with_a(TEAL, a_para), 7 if para_focus > 0.8 else 5,
                p_para, 22, 21,
            )

    p_perp = p("comp_perp", D_CPERP)
    if p_perp > 0.0 and "comp_perp" in starts:
        ex = exit_progress(beat, "comp_perp", t)
        a_perp = p_perp * (1.0 - ex) * perp_focus
        if a_perp > 0.01:
            if perp_focus > 0.8:
                draw_arrow(draw, P, V, with_a(TEAL, 0.16 * a_perp), 17, p_perp, 25, 25)
            draw_arrow(
                draw, P, V, with_a(TEAL, a_perp), 7 if perp_focus > 0.8 else 5,
                p_perp, 22, 21,
            )

    # 8. Teal halo on the pivot when the parallel component is the focus:
    #    its line of action passes through O.
    if focus == "para" and "comp_para" in starts:
        halo_p = p("comp_para", D_CPARA)
        if halo_p > 0.0:
            rr = 24.0 + (1.0 - halo_p) * 8.0
            draw.ellipse(
                (O[0] - rr, O[1] - rr, O[0] + rr, O[1] + rr),
                outline=with_a(TEAL, 0.62 * halo_p), width=2,
            )

    # 9. Curved moment arrow around the pivot.
    p_mom = p("moment", D_MOMENT)
    if p_mom > 0.0 and "moment" in starts:
        draw_arc_arrow(
            draw, O, 41.0, 195.0, 332.0,
            with_a(GOLD_BRIGHT, 0.96), 5, p_mom, 14.0, 13.0,
        )

    # 10. Applied force arrow, on top of the component arrows.
    p_force = p("force", D_FORCE)
    if p_force > 0.0:
        draw_arrow(draw, P, T, with_a(RED, 0.16), 18, p_force, 34, 32)
        draw_arrow(draw, P, T, with_a(RED, 1.0), 8, p_force, 30, 28)
        r = 6.5 * p_force
        draw.ellipse(
            (P[0] - r, P[1] - r, P[0] + r, P[1] + r),
            fill=with_a(WHITE, 0.96),
        )

    # 11. Angle arc above the lever, between OP and the line of action.
    p_arc = p("arc", D_ARC)
    if p_arc > 0.0:
        draw_arc(
            draw, P, g.arc_radius, 180.0, 180.0 + ANGLE,
            with_a(GOLD_BRIGHT, 0.95), 4, p_arc,
        )

    # 12. Pivot label.
    if p_piv > 0.0:
        draw.text(
            (O[0], O[1] + 34.0), "O", font=font("latin", 28),
            fill=with_a(GOLD_BRIGHT, p_piv * (1.0 - exit_progress(beat, "pivot", t))),
            anchor="ma",
        )

    # 13. Readouts.  Each one counts up from zero while it enters.
    boxes: Dict[str, Tuple[float, float, float, float]] = {}

    def chip_state(key: str) -> Tuple[float, float]:
        e = p(key, D_CHIP)
        ex = exit_progress(beat, key, t)
        return e * (1.0 - ex), ex

    if "l_chip" in starts:
        a_chip, ex = chip_state("l_chip")
        if a_chip > 0.01:
            start = starts["l_chip"] + 0.05
            value = count_text(t, LEVER, start, COUNT_DUR, LEVER_DECIMALS, " " + LENGTH_UNIT)
            boxes["l_chip"] = draw_readout(
                draw, (g.l_chip_center[0], g.l_chip_center[1] - 10.0 * ex),
                "L", value, VAL_L_FINAL, GOLD, a_chip,
            )

    if "f_chip" in starts:
        a_chip, ex = chip_state("f_chip")
        if a_chip > 0.01:
            start = starts["f_chip"] + 0.05
            value = count_text(t, FORCE, start, COUNT_DUR, FORCE_DECIMALS, " " + FORCE_UNIT)
            boxes["f_chip"] = draw_readout(
                draw, (g.f_chip_center[0], g.f_chip_center[1] - 10.0 * ex),
                "F", value, VAL_F_FINAL, RED, a_chip,
            )

    if "theta_chip" in starts:
        a_chip, ex = chip_state("theta_chip")
        if a_chip > 0.01:
            start = starts["theta_chip"] + 0.05
            value = count_text(t, ANGLE, start, COUNT_DUR, ANGLE_DECIMALS, "\u00b0")
            boxes["theta_chip"] = draw_readout(
                draw, (g.theta_chip_center[0], g.theta_chip_center[1] - 10.0 * ex),
                "\u03b8", value, VAL_THETA_FINAL, GOLD, a_chip,
            )

    if "d_chip" in starts:
        a_chip, ex = chip_state("d_chip")
        if a_chip > 0.01:
            mid = ((O[0] + D[0]) / 2.0, (O[1] + D[1]) / 2.0)
            cx, cy = place_d_chip(mid, starts)
            start = starts["d_chip"] + 0.05
            value = count_text(t, DIST, start, COUNT_DUR, DIST_DECIMALS, " " + LENGTH_UNIT)
            boxes["d_chip"] = draw_readout(
                draw, (cx, cy - 10.0 * ex),
                "d\u22a5", value, VAL_D_FINAL, GOLD, a_chip,
            )

    if "fpara_label" in starts:
        e = p("fpara_label", D_LABEL)
        ex = exit_progress(beat, "fpara_label", t)
        a_label = e * (1.0 - ex) * (para_focus if "comp_para" in starts else 1.0)
        if a_label > 0.01:
            boxes["fpara_label"] = draw_symbol_tag(
                draw, (g.fpara_label_center[0], g.fpara_label_center[1] - 8.0 * ex),
                "F\u2225", TEAL, a_label,
            )

    if "fperp_label" in starts:
        e = p("fperp_label", D_LABEL)
        ex = exit_progress(beat, "fperp_label", t)
        a_label = e * (1.0 - ex) * (perp_focus if "comp_perp" in starts else 1.0)
        if a_label > 0.01:
            tw, _ = symbol_tag_size("F\u22a5")
            cx = P[0] - 20.0 - tw / 2.0
            cy = P[1] + 0.58 * g.force_px * math.sin(ANGLE_RAD)
            boxes["fperp_label"] = draw_symbol_tag(
                draw, (cx, cy - 8.0 * ex), "F\u22a5", TEAL, a_label,
            )

    # 14. Route tags in the upper-right of the figure band (beats 4 and 8).
    if "tag_a" in starts:
        e = p("tag_a", D_TAG)
        ex = exit_progress(beat, "tag_a", t)
        a_tag = e * (1.0 - ex)
        if a_tag > 0.01:
            dx = 58.0 * (1.0 - e) + 46.0 * ex
            draw_route_tag(
                draw, float(FIG_RIGHT), 828.0, "01", "PERPENDICULAR DISTANCE",
                GOLD, a_tag, dx,
            )
    if "tag_b" in starts:
        e = p("tag_b", D_TAG)
        ex = exit_progress(beat, "tag_b", t)
        a_tag = e * (1.0 - ex)
        if a_tag > 0.01:
            dx = 58.0 * (1.0 - e) + 46.0 * ex
            draw_route_tag(
                draw, float(FIG_RIGHT), 876.0, "02", "FORCE COMPONENTS",
                TEAL, a_tag, dx,
            )

    # 15. Two matching highlight rings for the summary beats.
    if "rings" in starts:
        p_ring = p("rings", D_RING)
        if p_ring > 0.0 and "d_chip" in boxes and "fperp_label" in boxes:
            pulse = 0.78 + 0.22 * math.sin((t - starts["rings"]) * 2.0 * math.pi * 0.8)
            draw_highlight(draw, boxes["d_chip"], GOLD_BRIGHT, p_ring * pulse)
            draw_highlight(draw, boxes["fperp_label"], TEAL, p_ring * pulse)


# ---------------------------------------------------------------------------
# 9. Title and caption bands
# ---------------------------------------------------------------------------


def draw_title(draw: ImageDraw.ImageDraw, beat: BeatSpec, beat_index: int, t: float) -> None:
    if t < 0.0:
        return
    ex = 0.0
    if beat.title_exit is not None:
        start, duration = beat.title_exit
        ex = ease_in_cubic(clamp((t - start) / duration))
    alpha = 1.0 - ex
    if alpha <= 0.01:
        return

    e1 = ease_out_cubic(clamp((t - 0.08) / 0.50))
    e2 = ease_out_cubic(clamp((t - 0.24) / 0.55))
    e3 = ease_out_cubic(clamp((t - 0.42) / 0.55))

    if e1 > 0.0:
        a1 = e1 * alpha
        draw.text(
            (TITLE_LEFT, TITLE_EYEBROW_Y + (1.0 - e1) * 12.0 - ex * 10.0),
            beat.eyebrow, font=font("latin", TITLE_EYEBROW_SIZE),
            fill=with_a(GOLD, a1), anchor="la",
        )
    if e2 > 0.0:
        a2 = e2 * alpha
        face = font("latin", TITLE_SIZES[beat_index])
        draw.text(
            (TITLE_LEFT, TITLE_MAIN_Y + (1.0 - e2) * 26.0 - ex * 14.0),
            beat.title, font=face, fill=with_a(WHITE, a2), anchor="la",
        )
    if e3 > 0.0:
        a3 = e3 * alpha
        draw.text(
            (TITLE_RIGHT, TITLE_TAG_Y + (1.0 - e3) * 5.0 - ex * 10.0),
            beat.arabic_tag, font=font("arabic", TITLE_TAG_SIZE),
            fill=with_a(GOLD_BRIGHT, a3), anchor="ra", direction="rtl",
        )


def draw_caption(frame: Image.Image, beat: BeatSpec, beat_index: int, t: float) -> None:
    """Write the Arabic caption from right to left with a reveal progress value."""
    if t < 0.0:
        return
    ex = 0.0
    if beat.caption_exit is not None:
        start, duration = beat.caption_exit
        ex = ease_in_cubic(clamp((t - start) / duration))
    alpha = 1.0 - ex
    if alpha <= 0.01:
        return

    reveal = clamp((t - beat.cap_start) / beat.cap_dur)
    if reveal <= 0.0:
        return

    layout = CAPTION_LAYOUTS[beat_index]
    face = font("arabic", layout.font_size)
    total_width = sum(layout.widths)
    written = reveal * total_width
    dy = -12.0 * ex
    colour = with_a(WHITE, alpha)
    pad = 14
    overhang = 4
    layer_height = layout.line_height + int(round(layout.font_size * 0.60)) + 8

    before = 0.0
    for i, line in enumerate(beat.caption):
        line_w = layout.widths[i]
        shown_f = clamp(written - before, 0.0, line_w)
        before += line_w
        if shown_f <= 0.25:
            continue
        slot_w = int(math.ceil(line_w))
        shown = int(round(shown_f * (slot_w / line_w))) if line_w > 0 else 0
        if shown <= 0:
            continue

        # Render the whole shaped line once, then reveal its right-hand columns.
        layer = Image.new("RGBA", (slot_w + 2 * pad, layer_height), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.text(
            (pad + slot_w, 0), line, font=face, fill=colour,
            anchor="ra", direction="rtl",
        )
        right_col = pad + slot_w
        left_col = max(0, right_col - shown - overhang)
        crop = layer.crop((left_col, 0, min(layer.width, right_col + overhang), layer_height))
        # The shaped line's right edge stays on CAPTION_RIGHT while it reveals.
        paste_x = CAPTION_RIGHT - (right_col - left_col)
        paste_y = int(round(layout.top_y + i * layout.line_height + dy))
        frame.paste(crop, (int(round(paste_x)), paste_y), crop)


# ---------------------------------------------------------------------------
# 10. Persistent header and equation rail
# ---------------------------------------------------------------------------


def draw_rich_line(
    draw: ImageDraw.ImageDraw,
    x: float,
    baseline: float,
    segments: Sequence[Tuple[str, ImageFont.FreeTypeFont, float, Tuple[int, int, int]]],
) -> float:
    for text, face, dy, colour in segments:
        draw.text((x, baseline + dy), text, font=face, fill=with_a(colour, 1.0), anchor="ls")
        x += face.getlength(text)
    return x


def draw_persistent(draw: ImageDraw.ImageDraw, header_index: int) -> None:
    """Header, progress segments and the equation rail.

    This runs after the beat content and after any wipe, so no transition
    covers the equations.  All equation text is drawn at full opacity.
    """
    # ---- top header (outside the three content bands) ----
    rounded_box(draw, (80, 142, 86, 170), 3, fill=with_a(GOLD, 1.0))
    draw.text(
        (104, 136), "MOMENT OF A FORCE", font=font("latin", 32),
        fill=with_a(WHITE, 1.0), anchor="la",
    )
    draw.text(
        (1000, 140), f"{header_index + 1:02d} / 08", font=font("latin", 28),
        fill=with_a(GOLD, 1.0), anchor="ra",
    )
    draw.text(
        (104, 184), "PERPENDICULAR DISTANCE  \u00d7  FORCE COMPONENTS",
        font=font("latin", 21), fill=with_a(MUTED, 1.0), anchor="la",
    )
    count = len(BEATS)
    gap = 10.0
    seg_w = (TITLE_RIGHT - TITLE_LEFT - gap * (count - 1)) / count
    for i in range(count):
        x0 = TITLE_LEFT + i * (seg_w + gap)
        x1 = x0 + seg_w
        colour = GOLD if i < header_index else GOLD_BRIGHT if i == header_index else (34, 48, 70)
        draw.rounded_rectangle(
            (round(x0), 246, round(x1), 253), radius=3,
            fill=with_a(colour, 1.0),
        )

    # ---- the moment equation, always on top and always opaque ----
    x0, y0, x1, y1 = RAIL_BOX
    draw.rounded_rectangle(
        (x0, y0, x1, y1), radius=24,
        fill=(10, 20, 36, 255), outline=with_a(GOLD, 0.86), width=2,
    )
    draw.rounded_rectangle(
        (x0 + 18, y0 + 24, x0 + 23, y1 - 22), radius=2,
        fill=with_a(GOLD, 1.0),
    )

    f_main = font("latin", 46)
    f_sub = font("latin", 27)
    f_small = font("latin", 28)
    main_baseline = y0 + 62.0
    sub_baseline = y0 + 124.0
    left_x = x0 + 44.0

    main_segments = (
        ("M", f_main, 0.0, WHITE),
        ("O", f_sub, 8.0, GOLD_BRIGHT),
        (" = F \u00d7 d", f_main, 0.0, WHITE),
        ("\u22a5", f_sub, 8.0, GOLD_BRIGHT),
        (" = (F \u00d7 sin \u03b8) \u00d7 L", f_main, 0.0, WHITE),
    )
    draw_rich_line(draw, left_x, main_baseline, main_segments)

    sub_segments = (
        ("F\u22a5", f_small, 0.0, TEAL),
        (" = F \u00d7 sin \u03b8    ", f_small, 0.0, WHITE),
        ("F\u2225", f_small, 0.0, TEAL),
        (" = F \u00d7 cos \u03b8    ", f_small, 0.0, WHITE),
        ("d\u22a5", f_small, 0.0, GOLD_BRIGHT),
        (" = L \u00d7 sin \u03b8", f_small, 0.0, WHITE),
    )
    draw_rich_line(draw, left_x, sub_baseline, sub_segments)


# ---------------------------------------------------------------------------
# 11. Frame assembly
# ---------------------------------------------------------------------------


def render_beat_frame(beat_index: int, local_t: float, background: Image.Image) -> Image.Image:
    beat = BEATS[beat_index]
    frame = background.copy()
    draw = ImageDraw.Draw(frame, "RGBA")
    draw_title(draw, beat, beat_index, local_t)
    draw_figure(draw, beat, local_t)
    draw_caption(frame, beat, beat_index, local_t)
    return frame


def apply_wipe(
    old_frame: Image.Image,
    new_frame: Image.Image,
    progress: float,
) -> Image.Image:
    """Vertical top-to-bottom wipe with a thin gold edge."""
    p = ease_in_out_cubic(clamp(progress))
    edge = int(round(-WIPE_GLOW + p * (H + 2 * WIPE_GLOW)))
    out = old_frame
    cut = max(0, min(H, edge))
    if cut < H:
        out.paste(new_frame.crop((0, cut, W, H)), (0, cut))
    if -40 <= edge <= H + 40:
        draw = ImageDraw.Draw(out, "RGBA")
        if 0 <= edge <= H:
            draw.rectangle((0, edge - 18, W, edge + 18), fill=with_a(GOLD, 0.10))
            draw.rectangle((0, edge - 6, W, edge + 6), fill=with_a(GOLD_BRIGHT, 0.28))
            draw.rectangle(
                (0, edge - WIPE_EDGE_WIDTH // 2, W, edge + WIPE_EDGE_WIDTH // 2),
                fill=with_a(GOLD_BRIGHT, 1.0),
            )
            draw.rectangle((0, edge - 1, W, edge + 1), fill=(255, 242, 205, 255))
    return out


def render_frame(frame_index: int, background: Optional[Image.Image] = None) -> Image.Image:
    ensure_prepared()
    if background is None:
        background = make_background()
    t = frame_index / FPS

    transition = None
    for i in range(len(BEATS) - 1):
        boundary = BEAT_STARTS[i + 1]
        if boundary - WIPE_HALF <= t < boundary + WIPE_HALF:
            transition = (i, boundary)
            break

    if transition is not None:
        old_i, boundary = transition
        new_i = old_i + 1
        old_local = t - BEAT_STARTS[old_i]
        new_local = t - (boundary - WIPE_HALF)
        old_frame = render_beat_frame(old_i, old_local, background)
        new_frame = render_beat_frame(new_i, new_local, background)
        wipe_p = (t - (boundary - WIPE_HALF)) / WIPE_DURATION
        out = apply_wipe(old_frame, new_frame, wipe_p)
        header_index = new_i if t >= boundary else old_i
    else:
        beat_index = len(BEATS) - 1
        for i in range(len(BEATS)):
            if t < BEAT_ENDS[i]:
                beat_index = i
                break
        local_t = t - BEAT_STARTS[beat_index]
        out = render_beat_frame(beat_index, local_t, background)
        header_index = beat_index

    # Persistent content goes on top of everything, including wipes.
    draw = ImageDraw.Draw(out, "RGBA")
    draw_persistent(draw, header_index)
    return out


# ---------------------------------------------------------------------------
# 12. ffmpeg pipe and main
# ---------------------------------------------------------------------------


def find_ffmpeg() -> str:
    if os.path.sep in FFMPEG_BIN or (os.path.altsep and os.path.altsep in FFMPEG_BIN):
        if os.path.isfile(FFMPEG_BIN) and os.access(FFMPEG_BIN, os.X_OK):
            return FFMPEG_BIN
        raise FileNotFoundError(f"ffmpeg executable not found: {FFMPEG_BIN}")
    found = shutil.which(FFMPEG_BIN)
    if found is None:
        raise FileNotFoundError(
            "ffmpeg was not found on PATH. Install ffmpeg or set FFMPEG_BIN."
        )
    return found


def build_ffmpeg_command(ffmpeg: str, output_path: str) -> List[str]:
    return [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-tune", "animation", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "-r", str(FPS),
        output_path,
    ]


def render_video(output_path: str) -> None:
    prepare_layouts()
    ffmpeg = find_ffmpeg()
    background = make_background()
    output = Path(output_path)
    if output.parent != Path(""):
        output.parent.mkdir(parents=True, exist_ok=True)

    cmd = build_ffmpeg_command(ffmpeg, str(output))
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Could not start ffmpeg: {exc}") from exc

    assert proc.stdin is not None
    try:
        for index in range(TOTAL_FRAMES):
            frame = render_frame(index, background)
            proc.stdin.write(frame.tobytes())
    except BrokenPipeError:
        pass
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    finally:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass

    return_code = proc.wait()
    if return_code != 0:
        raise RuntimeError(f"ffmpeg exited with status {return_code}.")
    print(f"Wrote {TOTAL_FRAMES} frames ({DURATION:.1f}s, {W}x{H}, {FPS} fps) to {output}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) > 1 or (args and args[0] in ("-h", "--help")):
        print("Usage: python moment_of_force.py [output.mp4]", file=sys.stderr)
        return 0 if args and args[0] in ("-h", "--help") else 2
    output_path = args[0] if args else OUTPUT_PATH
    try:
        render_video(output_path)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
