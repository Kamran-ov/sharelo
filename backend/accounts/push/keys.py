"""VAPID keys in the two forms the app uses: the browser's applicationServerKey (base64url of the
uncompressed P-256 point) and pywebpush's private key (base64url of the raw 32-byte scalar)."""

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from py_vapid.utils import b64urlencode


def generate() -> tuple[str, str]:
    vapid = Vapid02()
    vapid.generate_keys()
    public = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    private = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    return b64urlencode(public), b64urlencode(private)


def public_from_private(private: str) -> str:
    vapid = Vapid02.from_string(private_key=private)
    raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64urlencode(raw)
