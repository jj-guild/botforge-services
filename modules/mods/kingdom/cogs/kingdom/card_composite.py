"""Pillow renderer for the shared Kingdom card-activation composite.

The card artwork and all live values are inputs, never per-card constants.
Inter fonts are stored as base64 assets so the runtime needs no font download.
Discord buttons stay native and are deliberately not painted by default.
"""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    import discord

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
FONT_FILES = {
    "regular": "Inter-Regular.ttf.b64",
    "bold": "Inter-Bold.ttf.b64",
}
BACKGROUND = "#0d1017"
PANEL = "#1b1d23"
TEXT = "#f1f5f9"
MUTED = "#94a3b8"
GOLD = "#fbbf24"
GREEN = "#34d399"

_FONT_BYTES: dict[str, bytes] = {}
_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


@dataclass(frozen=True, slots=True)
class TextBlock:
    """One styled paragraph in the composite panel."""

    text: str
    style: str
    size: int
    color: str
    gap_before: int = 0
    gap_after: int = 0
    line_gap: int = 8


def _font(style: str, size: int) -> ImageFont.FreeTypeFont:
    key = (style, size)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    data = _FONT_BYTES.get(style)
    if data is None:
        encoded = (FONT_DIR / FONT_FILES[style]).read_bytes()
        data = base64.b64decode(encoded)
        _FONT_BYTES[style] = data
    loaded = ImageFont.truetype(BytesIO(data), size=size)
    _FONT_CACHE[key] = loaded
    return loaded


def _plain(text: str) -> str:
    """Remove Discord markdown that has no meaning inside a raster image."""
    return text.replace("**", "").replace("__", "").replace("`", "").strip()


def _wrap(draw: ImageDraw.ImageDraw, text: str, face: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Wrap text by measured pixel width, preserving explicit newlines."""
    result: list[str] = []
    for paragraph in _plain(text).splitlines() or [""]:
        words = [word for word in paragraph.split(" ") if word]
        if not words:
            result.append("")
            continue
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if current and draw.textlength(candidate, font=face) > max_width:
                result.append(current)
                current = word
            else:
                current = candidate
        if current:
            result.append(current)
    return result


def _blocks(
    *,
    title: str,
    lines: Sequence[str],
    owned_label: str,
    question: str,
    muted_indexes: set[int],
    scale: int,
) -> list[tuple[TextBlock, ImageFont.FreeTypeFont]]:
    return [
        (TextBlock(owned_label, "bold", 18, GREEN, gap_after=22, line_gap=5), _font("bold", 18 * scale)),
        (TextBlock(title, "bold", 40, TEXT, gap_after=24, line_gap=8), _font("bold", 40 * scale)),
        *[
            (
                TextBlock(
                    line,
                    "regular",
                    22 if index in muted_indexes else 25,
                    MUTED if index in muted_indexes else TEXT,
                    gap_after=14,
                    line_gap=9,
                ),
                _font("regular", (22 if index in muted_indexes else 25) * scale),
            )
            for index, line in enumerate(lines)
        ],
        (TextBlock(question, "bold", 27, GOLD, gap_before=10, line_gap=8), _font("bold", 27 * scale)),
    ]


def _draw_buttons(
    draw: ImageDraw.ImageDraw,
    *,
    width: int,
    height: int,
    margin: int,
    button_h: int,
    labels: tuple[str, str],
    scale: int,
) -> None:
    """Paint optional proof buttons; production keeps native Discord buttons."""
    gap = 18 * scale
    y = (height - button_h + 18) * scale
    button_w = (width * scale - 2 * margin * scale - gap) // 2
    boxes = [
        (margin * scale, y, margin * scale + button_w, y + (button_h - 18) * scale),
        (margin * scale + button_w + gap, y, margin * scale + 2 * button_w + gap, y + (button_h - 18) * scale),
    ]
    draw.rounded_rectangle(boxes[0], radius=12 * scale, fill="#059669")
    draw.rounded_rectangle(boxes[1], radius=12 * scale, fill="#251b25", outline="#ef4444", width=2 * scale)
    face = _font("bold", 25 * scale)
    for box, label, color in zip(boxes, labels, ("#ffffff", "#fca5a5"), strict=True):
        bbox = draw.textbbox((0, 0), label, font=face)
        text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(
            ((box[0] + box[2] - text_w) // 2, (box[1] + box[3] - text_h) // 2 - bbox[1]),
            label,
            font=face,
            fill=color,
        )


def composite_card_png(
    art: bytes,
    *,
    title: str,
    lines: Sequence[str],
    stock: int,
    owned_label: str,
    question: str,
    muted_indexes: Sequence[int] = (),
    include_buttons: bool = False,
    button_labels: tuple[str, str] = ("Jouer la carte", "Annuler"),
) -> bytes:
    """Return a clean antialiased PNG with artwork left and live text right."""
    scale = 2
    image = Image.open(BytesIO(art)).convert("RGB")
    card_w = 400
    card_h = max(1, round(card_w * image.height / image.width))
    margin, gap, panel_w, pad = 28, 28, 500, 28
    button_h = 76 if include_buttons else 0
    width = margin * 2 + card_w + gap + panel_w

    measure = ImageDraw.Draw(Image.new("RGB", (8, 8), BACKGROUND))
    blocks = _blocks(
        title=title,
        lines=lines,
        owned_label=owned_label.format(stock=stock),
        question=question,
        muted_indexes=set(muted_indexes),
        scale=scale,
    )
    max_text_w = (panel_w - 2 * pad) * scale
    content_y = pad * scale
    wrapped_blocks: list[tuple[TextBlock, ImageFont.FreeTypeFont, list[str]]] = []
    for block, face in blocks:
        content_y += block.gap_before * scale
        wrapped = _wrap(measure, block.text, face, max_text_w)
        wrapped_blocks.append((block, face, wrapped))
        content_y += len(wrapped) * (block.size * scale + block.line_gap * scale)
        content_y += block.gap_after * scale
    panel_h = max(card_h, math.ceil(content_y / scale) + pad)
    body_h = max(card_h, panel_h) + margin * 2
    height = body_h + button_h
    canvas = Image.new("RGB", (width * scale, height * scale), BACKGROUND)
    draw = ImageDraw.Draw(canvas)

    card = image.resize((card_w * scale, card_h * scale), Image.Resampling.LANCZOS)
    card_x = margin * scale
    card_y = (margin + (body_h - margin * 2 - card_h) // 2) * scale
    canvas.paste(card, (card_x, card_y))

    panel_x = (margin + card_w + gap) * scale
    panel_y = (margin + (body_h - margin * 2 - panel_h) // 2) * scale
    draw.rounded_rectangle(
        (panel_x, panel_y, panel_x + panel_w * scale, panel_y + panel_h * scale),
        radius=18 * scale,
        fill=PANEL,
    )
    draw.rectangle((panel_x, panel_y, panel_x + 5 * scale, panel_y + panel_h * scale), fill=GOLD)

    x = panel_x + pad * scale
    y = panel_y + pad * scale
    for block, face, wrapped in wrapped_blocks:
        y += block.gap_before * scale
        for line in wrapped:
            draw.text((x, y), line, font=face, fill=block.color)
            y += block.size * scale + block.line_gap * scale
        y += block.gap_after * scale

    if include_buttons:
        _draw_buttons(
            draw,
            width=width,
            height=height,
            margin=margin,
            button_h=button_h,
            labels=button_labels,
            scale=scale,
        )

    result = canvas.resize((width, height), Image.Resampling.LANCZOS)
    output = BytesIO()
    result.save(output, format="PNG", optimize=True)
    return output.getvalue()


async def card_composite_file(
    card: str,
    *,
    title: str,
    lines: Sequence[str],
    stock: int,
    owned_label: str,
    question: str,
    muted_indexes: Sequence[int] = (),
    filename: str | None = None,
) -> discord.File | None:
    """Fetch one artwork through the mod seam and return a Discord file."""
    import discord

    from .marche_art import card_bytes

    art = await card_bytes(card)
    if art is None:
        return None
    png = composite_card_png(
        art,
        title=title,
        lines=lines,
        stock=stock,
        owned_label=owned_label,
        question=question,
        muted_indexes=muted_indexes,
    )
    return discord.File(BytesIO(png), filename=filename or f"{card}.png")
