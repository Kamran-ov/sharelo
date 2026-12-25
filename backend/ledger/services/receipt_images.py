"""What becomes of an uploaded receipt file (070, ADR 028). No database and no folder here.

A photo is never kept as it came. Its pixels are copied into a new picture, and only that is
saved, so a place, a comment, a second picture or anything after the end cannot survive.
"""

import io
import struct
import threading
from typing import BinaryIO

from PIL import Image, UnidentifiedImageError

from ledger.errors import LedgerError

# frontend/src/lib/receiptImage.ts applies the same rule before the upload; both read
# tests/fixtures/070_receipt_sizes.json.
LONG_SIDE = 2000
# A till receipt is long and narrow: shrinking 1000 x 5000 to a long side of 2000 would leave it
# 400 wide, and nobody could read it.
SHORT_SIDE = 1000
PREVIEW = (400, 200)
# A JPEG can be decoded smaller than it is, the others cannot: 50 megapixels of WebP took 830 MB
# (docs/adr/028). The app always sends a JPEG; this is for whoever writes to the API directly.
MAX_JPEG_PIXELS = 50_000_000
MAX_OTHER_PIXELS = 16_000_000
QUALITY = 85
TAIL = 2048  # where a PDF's end marker must be

# One picture at a time in this process: decoding can take hundreds of MB, and the server is small.
_decoding = threading.Lock()

_TURN = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}
_ORIENTATION = 0x0112
_HEIC = (b"heic", b"heix", b"hevc", b"heim", b"heis", b"hevm", b"hevs", b"mif1", b"msf1")

_NOT_SUPPORTED = "Only photos (JPEG, PNG, WebP) and PDF files can be added."


def _too_large(limit: int) -> str:
    return f"The picture has more than {limit // 1_000_000} megapixels."


def fitted(width: int, height: int, long: int = LONG_SIDE, short: int = SHORT_SIDE):
    """The size to shrink to: the long side to `long`, but the short side never below `short`;
    never larger than it was."""
    small, big = min(width, height), max(width, height)
    top, bottom = (long, big) if long * small >= short * big else (short, small)
    if top >= bottom:
        return width, height
    return tuple(max(1, (side * top * 2 + bottom) // (bottom * 2)) for side in (width, height))


def kind_of(file: BinaryIO) -> str:
    """`photo` or `pdf`, from the content; the name and type the sender claims do not count."""
    file.seek(0)
    head = file.read(16)
    if head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        return "photo"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "photo"
    if head[4:8] == b"ftyp" and head[8:12] in _HEIC:
        raise LedgerError(
            "file_type_not_supported",
            "This is an iPhone photo (HEIC). Open it on your iPhone or save it as JPEG.",
        )
    if head.startswith(b"%PDF-"):
        file.seek(0, io.SEEK_END)
        file.seek(max(0, file.tell() - TAIL))
        if b"%%EOF" in file.read():
            return "pdf"
        raise LedgerError("file_damaged", "This PDF is not complete.")
    raise LedgerError("file_type_not_supported", _NOT_SUPPORTED)


def clean_photo(file: BinaryIO) -> tuple[bytes, int, int]:
    """A new upright JPEG of the picture and its size."""
    file.seek(0)
    try:
        with _decoding, Image.open(file, formats=("JPEG", "PNG", "WEBP")) as im:
            limit = MAX_JPEG_PIXELS if im.format in ("JPEG", "MPO") else MAX_OTHER_PIXELS
            if im.width * im.height > limit:
                raise LedgerError("image_too_large", _too_large(limit))
            turn = _TURN.get(im.getexif().get(_ORIENTATION, 1))
            out = _shrunk(im, fitted(im.width, im.height))
        if turn is not None:
            out = out.transpose(turn)
        return _jpeg(out), out.width, out.height
    except Image.DecompressionBombError:
        raise LedgerError("image_too_large", _too_large(MAX_JPEG_PIXELS)) from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError, struct.error):
        # What Pillow raises for a cut-off or broken picture, depending on where it breaks.
        raise LedgerError("file_damaged", "This picture cannot be read.") from None


def preview(data: bytes) -> bytes:
    """A small copy of a stored photo, made for each request."""
    with _decoding, Image.open(io.BytesIO(data), formats=("JPEG",)) as im:
        return _jpeg(_shrunk(im, fitted(im.width, im.height, *PREVIEW)))


def _shrunk(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    # A JPEG can be decoded at 1/2, 1/4 or 1/8 directly; the result is never below `size`.
    im.draft("RGB", size)
    im.load()
    picture: Image.Image = im
    if picture.mode.startswith("I"):  # 16 bits per pixel: a plain convert would turn it white
        picture = picture.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    if picture.has_transparency_data:
        picture = picture.convert("RGBA")
    elif picture.mode != "RGB":
        picture = picture.convert("RGB")
    if picture.size != size:
        picture = picture.resize(size, Image.Resampling.LANCZOS)
    # A new picture, not `picture` itself: Pillow writes a comment or a profile it once read.
    new = Image.new("RGB", size, "white")
    new.paste(picture, mask=picture if picture.mode == "RGBA" else None)
    return new


def _jpeg(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=QUALITY, optimize=True)
    return out.getvalue()
