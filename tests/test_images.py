"""M4 Task 3: image processing for the website."""

import os
from pathlib import Path

import pytest
from PIL import Image

from app.images import MAX_BYTES, ImageError, process_image, safe_slug


def make_jpeg(path: Path, size=(200, 100), orientation=None, gps=False, color=(200, 30, 30)):
    im = Image.new("RGB", size, color)
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    if gps:
        ifd = exif.get_ifd(0x8825)
        ifd[1], ifd[2], ifd[3], ifd[4] = "N", (41.0, 57.0, 0.0), "W", (73.0, 2.0, 0.0)
        exif[0x8825] = ifd
        exif[0x010F] = "PhoneMaker"
    im.save(path, "JPEG", exif=exif.tobytes())
    return path


def test_exif_orientation_applied_then_all_metadata_stripped(tmp_path):
    src = make_jpeg(tmp_path / "a.jpg", (200, 100), orientation=6, gps=True)
    assert len(Image.open(src).getexif()) > 0  # the test image really has metadata
    out = process_image(src, tmp_path / "out", 1600, name="a")
    with Image.open(out.path) as im:
        assert im.size == (100, 200)  # rotated by the orientation tag
        assert len(im.getexif()) == 0
        assert not im.getexif().get_ifd(0x8825)
    assert b"PhoneMaker" not in out.path.read_bytes() and out.ext == ".jpg"


def test_downscales_to_max_width_keeping_aspect(tmp_path):
    src = make_jpeg(tmp_path / "a.jpg", (3200, 1600))
    out = process_image(src, tmp_path / "out", 1600, name="big")
    assert (out.width, out.height) == (1600, 800)
    with Image.open(out.path) as im:
        assert im.size == (1600, 800)


def test_small_image_not_upscaled(tmp_path):
    src = make_jpeg(tmp_path / "a.jpg", (300, 200))
    out = process_image(src, tmp_path / "out", 1600, name="s")
    assert (out.width, out.height) == (300, 200)


@pytest.mark.parametrize("fmt,ext", [("PNG", ".png"), ("JPEG", ".jpg"), ("WEBP", ".webp")])
def test_formats_keep_their_type(tmp_path, fmt, ext):
    src = tmp_path / "x.bin"  # the file name must not matter
    Image.new("RGB", (50, 50), (1, 2, 3)).save(src, fmt)
    out = process_image(src, tmp_path / "out", 1600, name="p")
    assert out.ext == ext and out.path.suffix == ext and out.size == out.path.stat().st_size


def test_gif_is_refused(tmp_path):
    src = tmp_path / "a.gif"
    Image.new("P", (10, 10)).save(src, "GIF")
    with pytest.raises(ImageError, match="JPEG or PNG"):
        process_image(src, tmp_path / "out", 1600)


def test_over_1MB_after_processing_rejected(tmp_path):
    src = tmp_path / "noise.png"
    Image.frombytes("RGB", (1000, 1000), os.urandom(3_000_000)).save(src, "PNG")
    with pytest.raises(ImageError, match="too large"):
        process_image(src, tmp_path / "out", 1600)
    assert MAX_BYTES == 1024 * 1024
    assert not list((tmp_path / "out").glob("*"))  # nothing left behind


def test_non_image_bytes_rejected_even_if_named_jpg(tmp_path):
    src = tmp_path / "evil.jpg"
    src.write_bytes(b"<?php echo 'hi'; ?>" * 50)
    with pytest.raises(ImageError):
        process_image(src, tmp_path / "out", 1600)


def test_truncated_image_rejected(tmp_path):
    src = make_jpeg(tmp_path / "a.jpg", (400, 400))
    src.write_bytes(src.read_bytes()[:200])
    with pytest.raises(ImageError):
        process_image(src, tmp_path / "out", 1600)


def test_decompression_bomb_rejected_without_decoding(tmp_path):
    src = tmp_path / "bomb.png"
    Image.new("1", (20000, 20000), 1).save(src, "PNG")  # tiny file, 400 megapixels
    assert src.stat().st_size < 500_000
    with pytest.raises(ImageError, match="pixels"):
        process_image(src, tmp_path / "out", 1600)


def test_safe_slug_handles_unicode_spaces_and_traversal():
    assert safe_slug("../My Photo é.JPG") == "my-photo-e"
    assert safe_slug("..\\..\\x/ÿ__A b.png") == "y-a-b"
    assert safe_slug("   ") == "image"
    assert safe_slug(".hidden") == "hidden"
    assert len(safe_slug("a" * 200)) == 60


@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_image_between_our_cap_and_pillows_error_threshold_is_rejected(tmp_path):
    src = tmp_path / "big.png"
    Image.new("1", (10000, 10000), 1).save(src, "PNG")  # 100 megapixels: Pillow only warns here
    with pytest.raises(ImageError, match="pixels"):
        process_image(src, tmp_path / "out", 1600)
