"""Receipt files (070). A file is reached only through its group and its live expense, by the check
every other group route has; its random address alone opens nothing."""

import uuid

from django.http import FileResponse, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from ledger.api import serializers as sz
from ledger.api.access import GroupScopedView
from ledger.errors import LedgerError
from ledger.models import Expense, Receipt, ReceiptKind
from ledger.services import receipt_images, receipts
from sharelo import params

CONTENT_TYPES = {ReceiptKind.PHOTO: "image/jpeg", ReceiptKind.PDF: "application/pdf"}


class ReceiptScopedView(GroupScopedView):
    def expense(self, eid: int) -> Expense:
        found = Expense.objects.filter(group=self.group, pk=eid).first()
        if found is None:
            raise LedgerError("not_found")
        return found


class ReceiptListView(ReceiptScopedView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.ReceiptUploadSerializer},
        responses={200: sz.ReceiptOutSerializer, 201: sz.ReceiptOutSerializer},
        description="One photo or PDF, at most 10,485,760 bytes. 200: this `upload_id` is here "
        "already, and nothing was added.",
    )
    def post(self, request, group_id, eid):
        expense = self.expense(eid)
        data = sz.ReceiptUploadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        file = data.validated_data["file"]
        row, new = receipts.add_receipt(
            self.group,
            expense.pk,
            file,
            file.size,
            data.validated_data["upload_id"],
            self.me.profile,
        )
        return Response(sz.ReceiptOutSerializer(row).data, status=201 if new else 200)


class ReceiptView(ReceiptScopedView):
    def _row(self, eid: int, public_id: uuid.UUID) -> tuple[Expense, Receipt]:
        expense = self.expense(eid)
        return expense, receipts.get_receipt(expense, public_id)

    @extend_schema(
        parameters=[
            OpenApiParameter("size", str, enum=["preview"], description="a small copy of a photo"),
            OpenApiParameter("download", int, enum=[0, 1], description="1: with a file name"),
        ],
        responses={
            (200, "image/jpeg"): OpenApiTypes.BINARY,
            (200, "application/pdf"): OpenApiTypes.BINARY,
        },
    )
    def get(self, request, group_id, eid, public_id):
        query = request.query_params
        small = params.choice_param(query, "size", ("preview",), default=None)
        download = params.choice_param(query, "download", ("0", "1"), default="0") == "1"
        expense, row = self._row(eid, public_id)
        if small and row.kind != ReceiptKind.PHOTO:
            raise LedgerError("invalid_parameter", "size='preview': only a photo has one")
        file = receipts.open_file(row)
        if small:
            with file:
                data = receipt_images.preview(file.read())
            response = HttpResponse(data, content_type="image/jpeg")
        else:
            # Named here, or FileResponse would send the name the file has on the disk.
            response = FileResponse(
                file, filename="receipt", content_type=CONTENT_TYPES[ReceiptKind(row.kind)]
            )
        # A PDF never opens inside the app's own address: it can hold scripts and forms.
        if download or row.kind == ReceiptKind.PDF:
            name = receipts.download_name(expense, row)
            response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        return response

    @extend_schema(responses={204: None})
    def delete(self, request, group_id, eid, public_id):
        receipts.remove_receipt(self._row(eid, public_id)[1])
        return Response(status=204)
