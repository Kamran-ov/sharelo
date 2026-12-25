"""NAIVE first version for the red proof of the KEY tests; replaced in the next commit."""

import hashlib
import uuid

from django.conf import settings
from django.http import HttpResponse
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from ledger.errors import LedgerError
from ledger.models import Receipt


class ReceiptListView(CsrfProtectedAPIView):
    parser_classes = [MultiPartParser]

    def post(self, request, group_id, eid):
        raw = request.data["file"].read()
        name = f"{uuid.uuid4()}.jpg"
        settings.RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
        (settings.RECEIPTS_DIR / name).write_bytes(raw)
        row = Receipt.objects.create(
            expense_id=eid,
            kind="photo",
            file_name=name,
            bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            upload_id=request.data["upload_id"],
        )
        return Response({"id": str(row.public_id)}, status=201)


class ReceiptView(CsrfProtectedAPIView):
    def get(self, request, group_id, eid, public_id):
        row = Receipt.objects.filter(public_id=public_id).first()
        if row is None:
            raise LedgerError("not_found")
        raw = (settings.RECEIPTS_DIR / row.file_name).read_bytes()
        return HttpResponse(raw, content_type="image/jpeg")
