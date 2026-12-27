"""Files for the receipt tests (070): photos with something in every place a photo can hold text."""

import io
import struct
import uuid
from collections.abc import Callable

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import ExifTags, Image, PngImagePlugin

MARK = b"Zqxgps"
XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description exif:GPSLatitude="45,27.8N" '
    b'exif:GPSLongitude="9,11.4E">' + MARK + b"</rdf:Description></rdf:RDF></x:xmpmeta>"
)
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
CORNERS = ((250, 0, 0), (0, 200, 0), (0, 0, 250), (240, 220, 0))  # clockwise from top left


def picture(width: int = 80, height: int = 60) -> Image.Image:
    """Four coloured quarters, so a turned or mirrored picture can be told apart."""
    im = Image.new("RGB", (width, height))
    x, y = width // 2, height // 2
    for colour, box in zip(
        CORNERS,
        ((0, 0, x, y), (x, 0, width, y), (x, y, width, height), (0, y, x, height)),
        strict=True,
    ):
        im.paste(colour, box)
    return im


def corners(im: Image.Image) -> list[int]:
    """Which of CORNERS stands in each corner, clockwise from top left."""
    im = im.convert("RGB")
    w, h = im.size
    x, y = w // 8, h // 8
    found = []
    for at in ((x, y), (w - 1 - x, y), (w - 1 - x, h - 1 - y), (x, h - 1 - y)):
        pixel = im.getpixel(at)
        far = [sum(abs(a - b) for a, b in zip(pixel, c, strict=True)) for c in CORNERS]
        found.append(far.index(min(far)))
    return found


def exif(orientation: int = 1, gps: bool = True) -> Image.Exif:
    data = Image.Exif()
    data[ExifTags.Base.Orientation] = orientation
    data[ExifTags.Base.ImageDescription] = MARK.decode()
    if gps:
        place = data.get_ifd(ExifTags.IFD.GPSInfo)
        place[ExifTags.GPS.GPSLatitudeRef] = "N"
        place[ExifTags.GPS.GPSLatitude] = (45.0, 27.0, 48.0)
        place[ExifTags.GPS.GPSLongitudeRef] = "E"
        place[ExifTags.GPS.GPSLongitude] = (9.0, 11.0, 24.0)
    return data


def encoded(im: Image.Image, kind: str = "JPEG", **options) -> bytes:
    out = io.BytesIO()
    im.save(out, kind, **options)
    return out.getvalue()


def photo(width: int = 80, height: int = 60) -> bytes:
    return encoded(picture(width, height), quality=95)


def _png_with_text() -> bytes:
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", MARK.decode())
    info.add_itxt("XML:com.adobe.xmp", XMP.decode())
    return encoded(picture(), "PNG", exif=exif(), pnginfo=info)


def _two_pictures() -> bytes:
    """What an iPhone writes: a second JPEG, with its own EXIF, behind the first."""
    second = picture(40, 30)
    second.encoderinfo = {"exif": exif()}
    return encoded(picture(), "MPO", save_all=True, append_images=[second], exif=exif())


# Every way a photo can carry a place. Each holds MARK; the ones named in WITH_GPS a GPS block too.
CARRIERS: dict[str, Callable[[], bytes]] = {
    "jpeg exif": lambda: encoded(picture(), exif=exif()),
    "jpeg xmp": lambda: encoded(picture(), xmp=XMP),
    "jpeg comment": lambda: encoded(picture(), comment=MARK),
    "jpeg two pictures": _two_pictures,
    "jpeg bytes after the end": lambda: photo() + MARK + XMP,
    "png": _png_with_text,
    "webp": lambda: encoded(picture(), "WEBP", exif=exif(), xmp=XMP),
}
WITH_GPS = ("jpeg exif", "jpeg two pictures", "png", "webp")
# The GPS pointer tag with its type and count, in both byte orders, as EXIF stores it.
GPS_TAGS = (struct.pack("<HHI", 0x8825, 4, 1), struct.pack(">HHI", 0x8825, 4, 1), b"GPSLatitude")


def upload(client, group_id: int, expense_id: int, raw: bytes, name="r.jpg", upload_id=None):
    return client.post(
        f"/api/groups/{group_id}/expenses/{expense_id}/receipts/",
        {
            "file": SimpleUploadedFile(name, raw),
            "upload_id": str(upload_id or uuid.uuid4()),
        },
        format="multipart",
    )


def body(response) -> bytes:
    return b"".join(response.streaming_content) if response.streaming else response.content
