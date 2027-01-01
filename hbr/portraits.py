"""Map public style metadata to optional, local-only thumbnails."""

import base64
import re
from html import escape
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_]{0,95}_R[0-9]{1,2}[a-z]?_Thumbnail\.webp")
LIMIT = 128 * 1024


def thumbnail_name(card):
    name = card.get("image")
    return name if isinstance(name, str) and NAME.fullmatch(name) else None


def webp(data):
    """Check the outer container and bound dimensions. Decoding belongs to the browser."""
    if not 30 <= len(data) <= LIMIT or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return False

    def number(start, size):
        return int.from_bytes(data[start : start + size], "little")

    if number(4, 4) != len(data) - 8:
        return False
    kind, size = data[12:16], number(16, 4)
    if size + 20 + (size % 2) > len(data):
        return False
    if kind == b"VP8X" and size == 10 and not data[20] & 2 and len(data) > 38:
        width, height = 1 + number(24, 3), 1 + number(27, 3)
    elif kind == b"VP8 " and size >= 10 and data[23:26] == b"\x9d\x01\x2a":
        width, height = number(26, 2) & 16383, number(28, 2) & 16383
    elif kind == b"VP8L" and size >= 5 and data[20] == 47:
        width, height = 1 + (number(21, 2) & 16383), 1 + (number(22, 3) >> 6 & 16383)
    else:
        return False
    return 0 < width <= 512 and 0 < height <= 512


def read_thumbnail(card):
    name = thumbnail_name(card)
    if not name:
        return None
    local = PROJECT / "local"
    icons = local / "icons"
    path = icons / name
    try:
        if local.is_symlink() or icons.is_symlink() or path.is_symlink() or not path.is_file():
            return None
        if path.resolve() != path or path.stat().st_size > LIMIT:
            return None
        with path.open("rb") as stream:
            data = stream.read(LIMIT + 1)
    except (OSError, RuntimeError):
        return None
    return data if webp(data) else None


def portrait(card, title):
    """Only emit a fixed image type. No paths, URLs or supplied HTML reach the page."""
    data = read_thumbnail(card)
    if not data:
        return ""
    mime = "image/webp"
    payload = base64.b64encode(data).decode("ascii")
    return f'<img alt="" title="{escape(title)}" src="data:{mime};base64,{payload}">'
