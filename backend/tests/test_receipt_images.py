"""070: what an uploaded file is, and what becomes of a photo. No database."""

import io
import json
from pathlib import Path

import pytest
from PIL import Image

from ledger.errors import LedgerError
from ledger.services import receipt_images
from ledger.services.receipt_images import clean_photo, fitted, kind_of, preview
from tests.receipts_kit import CARRIERS, PDF, corners, encoded, exif, photo, picture

SIZES = json.loads((Path(__file__).parent / "fixtures" / "070_receipt_sizes.json").read_text())


def cleaned(raw: bytes) -> Image.Image:
    data, width, height = clean_photo(io.BytesIO(raw))
    im = Image.open(io.BytesIO(data))
    assert (im.format, im.mode, im.size) == ("JPEG", "RGB", (width, height))
    return im


@pytest.mark.parametrize(("w", "h", "new_w", "new_h"), SIZES)
def test_long_side_shrinks_to_2000_but_short_side_never_below_1000(w, h, new_w, new_h):
    assert fitted(w, h) == (new_w, new_h)


def test_a_stored_photo_has_the_size_of_the_rule():
    assert cleaned(encoded(Image.new("L", (4032, 3024)))).size == (2000, 1500)
    assert cleaned(photo(800, 600)).size == (800, 600)


# What a camera writes for each way of holding it: `turn` makes the stored picture from the
# upright one, so undoing it must give the upright one back.
@pytest.mark.parametrize(
    ("orientation", "stored_as"),
    [
        (1, None),
        (2, Image.Transpose.FLIP_LEFT_RIGHT),
        (3, Image.Transpose.ROTATE_180),
        (4, Image.Transpose.FLIP_TOP_BOTTOM),
        (5, Image.Transpose.TRANSPOSE),
        (6, Image.Transpose.ROTATE_90),
        (7, Image.Transpose.TRANSVERSE),
        (8, Image.Transpose.ROTATE_270),
    ],
)
def test_every_direction_comes_out_upright(orientation, stored_as):
    upright = picture(80, 60)
    held = upright if stored_as is None else upright.transpose(stored_as)
    im = cleaned(encoded(held, quality=95, exif=exif(orientation)))
    assert im.size == (80, 60)
    assert corners(im) == [0, 1, 2, 3]


def test_transparent_parts_become_white():
    im = picture().convert("RGBA")
    im.paste((0, 0, 0, 0), (0, 0, 40, 30))
    out = cleaned(encoded(im, "PNG"))
    assert min(out.getpixel((10, 10))) > 245
    assert corners(out)[1:] == [1, 2, 3]


def test_a_16_bit_picture_keeps_its_greys():
    im = Image.new("I;16", (80, 60), 0x8000)
    assert abs(cleaned(encoded(im, "PNG")).getpixel((40, 30))[0] - 128) < 4


@pytest.mark.parametrize("mode", ["1", "L", "P", "CMYK"])
def test_other_colour_models_are_read(mode):
    kind = "JPEG" if mode == "CMYK" else "PNG"
    assert cleaned(encoded(picture().convert(mode), kind)).size == (80, 60)


def test_preview_is_small_and_keeps_a_narrow_receipt_readable():
    data, *_ = clean_photo(io.BytesIO(encoded(Image.new("L", (4032, 3024)))))
    assert Image.open(io.BytesIO(preview(data))).size == (400, 300)
    narrow, *_ = clean_photo(io.BytesIO(encoded(Image.new("L", (1000, 5000)))))
    assert Image.open(io.BytesIO(preview(narrow))).size == (200, 1000)


@pytest.mark.parametrize("raw", [CARRIERS[k]() for k in CARRIERS], ids=list(CARRIERS))
def test_photos_are_recognised_by_content(raw):
    assert kind_of(io.BytesIO(raw)) == "photo"


def test_a_pdf_is_recognised_and_a_cut_off_one_refused():
    assert kind_of(io.BytesIO(PDF)) == "pdf"
    with pytest.raises(LedgerError) as e:
        kind_of(io.BytesIO(PDF[:20] + b"x" * 5000))
    assert e.value.code == "file_damaged"


SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
REFUSED = {
    "text": b"just some text, renamed to .jpg",
    "svg with a script": SVG,
    "html that starts like a gif": b"GIF89a/*<html><script>alert(1)</script>*/",
    "gif": encoded(picture().convert("P"), "GIF"),
    "bmp": encoded(picture(), "BMP"),
    "pdf header later in the file": b"x" * 100 + PDF,
    "heic": b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1" + b"\x00" * 50,
}


@pytest.mark.parametrize("raw", REFUSED.values(), ids=list(REFUSED))
def test_everything_else_is_refused(raw):
    with pytest.raises(LedgerError) as e:
        kind_of(io.BytesIO(raw))
    assert e.value.code == "file_type_not_supported"


def test_an_iphone_photo_gets_its_own_sentence():
    with pytest.raises(LedgerError, match="iPhone"):
        kind_of(io.BytesIO(REFUSED["heic"]))


@pytest.mark.parametrize(
    "raw",
    [
        encoded(Image.effect_noise((400, 300), 60))[:9000],
        encoded(Image.effect_noise((400, 300), 60), "PNG")[:9000],
        b"\xff\xd8\xff" + b"\x00" * 200,
        b"\x89PNG\r\n\x1a\n",
    ],
    ids=["cut jpeg", "cut png", "jpeg start only", "png signature only"],
)
def test_a_broken_photo_is_refused(raw):
    with pytest.raises(LedgerError) as e:
        clean_photo(io.BytesIO(raw))
    assert e.value.code == "file_damaged"


def grey(width: int, height: int, kind: str) -> bytes:
    return encoded(Image.new("L", (width, height)), kind)


def test_pictures_up_to_the_pixel_limit_are_read():
    assert cleaned(grey(10_000, 5_000, "JPEG")).size == (2000, 1000)
    assert cleaned(grey(4_000, 4_000, "PNG")).size == (2000, 2000)


@pytest.mark.parametrize(
    ("width", "height", "kind", "limit"),
    [
        (10_000, 5_001, "JPEG", 50),
        # These two cannot be decoded smaller than they are.
        (4_000, 4_001, "PNG", 16),
        (4_000, 4_001, "WEBP", 16),
        (20_000, 20_000, "PNG", 50),  # Pillow's own alarm answers first
    ],
)
def test_too_many_megapixels_are_refused_before_decoding(monkeypatch, width, height, kind, limit):
    monkeypatch.setattr(
        receipt_images, "_shrunk", lambda *a: pytest.fail("the picture was decoded")
    )
    with pytest.raises(LedgerError, match=f"more than {limit} megapixels") as e:
        clean_photo(io.BytesIO(grey(width, height, kind)))
    assert e.value.code == "image_too_large"
