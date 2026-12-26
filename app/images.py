"""Photos sent over WhatsApp for the website: fix orientation, strip metadata, shrink (docs/06).

Phone photos carry GPS coordinates and camera data in EXIF and are several megabytes. Re-encoding
through Pillow without passing metadata back in drops all of it. The pixel limit is checked from the
image header before anything is decoded, so a tiny file that claims huge dimensions cannot exhaust
memory.
"""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 1024 * 1024
MAX_PIXELS = 64_000_000  # roughly a 64-megapixel camera
_EXT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


class ImageError(Exception):
    """Safe to show to the user."""


@dataclass
class ProcessedImage:
    path: Path
    ext: str
    width: int
    height: int
    size: int


def safe_slug(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    dot = base.rfind(".")
    if dot > 0:
        base = base[:dot]
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")[:60].strip("-")
    return slug or "image"


def process_image(
    src: Path, dest_dir: Path, max_width: int, name: str | None = None
) -> ProcessedImage:
    try:
        with Image.open(src) as opened:
            fmt = opened.format
            if fmt == "GIF":
                raise ImageError("I can't use GIFs on the site. Please send a JPEG or PNG.")
            if fmt not in _EXT:
                raise ImageError("That doesn't look like a JPEG, PNG or WEBP image.")
            if opened.width * opened.height > MAX_PIXELS:
                raise ImageError("That image has too many pixels for me to process.")
            opened.load()
            im = ImageOps.exif_transpose(opened)  # applies the orientation tag
    except ImageError:
        raise
    except Image.DecompressionBombError:
        raise ImageError("That image has too many pixels for me to process.") from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ImageError("I couldn't read that file as an image. Please send it again.") from None

    if im.width > max_width:
        im = im.resize((max_width, round(im.height * max_width / im.width)), Image.LANCZOS)

    ext = _EXT[fmt]
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"{safe_slug(name or src.stem)}{ext}"
    if fmt == "JPEG":
        im.convert("RGB").save(out, "JPEG", quality=85, optimize=True)
    elif fmt == "WEBP":
        im.save(out, "WEBP", quality=85)
    else:
        im.save(out, "PNG", optimize=True)
    size = out.stat().st_size
    if size > MAX_BYTES:
        out.unlink(missing_ok=True)
        raise ImageError(
            f"That image is still too large ({size // 1024} KB, limit {MAX_BYTES // 1024} KB) "
            "after shrinking. Please send a smaller or simpler picture."
        )
    return ProcessedImage(out, ext, im.width, im.height, size)
