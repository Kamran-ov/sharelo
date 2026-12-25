"""Reading the account export: since 070 a ZIP, so a word in it is not in the raw bytes."""

import io
import json
import zipfile


def unzip(response) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content))) as archive:
        assert archive.testzip() is None
        return {name: archive.read(name) for name in archive.namelist()}


def export_text(response) -> bytes:
    """The JSON as text, for looking a word up."""
    return unzip(response)["sharelo-export.json"]


def export_data(response) -> dict:
    return json.loads(export_text(response))
