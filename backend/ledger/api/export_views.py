"""The files behind "Export" (072): the lists and reports of `views.py` as CSV or XLSX.

The file is finished before the first byte is sent, so a failure is a normal error answer.
`file=`, not `format=`: DRF takes that name for content negotiation and answers 404.
"""

import datetime
from collections.abc import Sequence

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema

from accounts.api.csrf import CsrfProtectedAPIView
from ledger.api import views
from ledger.api.access import GroupScopedView, profile_of, require_profile
from ledger.services import exports, people, search, year_review
from ledger.services.exports import one_moment
from sharelo import params as params_
from sharelo.spreadsheet import CSV_TYPE, XLSX_TYPE, Sheet, Table, to_csv, to_xlsx

_FILE_PARAMS = [
    OpenApiParameter("file", str, enum=["xlsx", "csv"], description="default xlsx (072)"),
    OpenApiParameter(
        "separator",
        str,
        enum=["comma", "semicolon"],
        description="CSV only; semicolon also writes decimal commas. Default comma",
    ),
]
_PAYMENTS_PARAM = OpenApiParameter(
    "payments", int, enum=[0, 1], description="CSV only: 1 adds the payments as rows"
)
_FILE = {
    (200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY,
    (200, "text/csv"): OpenApiTypes.BINARY,
}
_EXPORT_LIST_PARAMS = [
    *(p for p in views._LIST_PARAMS if p.name != "page"),
    *_FILE_PARAMS,
    _PAYMENTS_PARAM,
]


def _file_params(params) -> tuple[str, str]:
    kind = params_.choice_param(params, "file", ("xlsx", "csv"), default="xlsx")
    separator = params_.choice_param(params, "separator", ("comma", "semicolon"), default="comma")
    assert kind is not None and separator is not None
    return kind, separator


def _answer(data: bytes, kind: str, name: str, part: str = "") -> HttpResponse:
    response = HttpResponse(data, content_type=XLSX_TYPE if kind == "xlsx" else CSV_TYPE)
    filename = exports.file_name(name, views.today(), kind, part)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _report_file(sheets: Sequence[Sheet], kind: str, separator, name: str, part: str):
    if kind == "xlsx":
        return _answer(to_xlsx(sheets), kind, name, part)
    tables: list[Table] = [t for s in sheets for t in s.tables]
    return _answer(to_csv(tables, separator), kind, name, part)


def _list_file(listing: exports.Listing, params, name: str) -> HttpResponse:
    kind, separator = _file_params(params)
    payments = params_.choice_param(params, "payments", ("0", "1"), default="0") == "1"
    if kind == "xlsx":
        return _answer(to_xlsx(exports.expense_sheets(listing)), kind, name)
    tables = exports.expense_csv(listing, payments=payments)
    return _answer(to_csv(tables, separator), kind, name)  # type: ignore[arg-type]


class GroupExpenseExportView(GroupScopedView):
    """The group's filtered list as a file; everyone who can read the list, guests too."""

    @extend_schema(
        parameters=[
            *_EXPORT_LIST_PARAMS,
            views._sort_param(search.SORTS),
            OpenApiParameter("payer", int, description="a member of this group who paid"),
            OpenApiParameter("share_of", int, description="a member with a share > 0 (063)"),
        ],
        responses=_FILE,
    )
    def get(self, request, group_id):
        filters, _, sort = views._filters(request, paged=False)
        profile = profile_of(request)
        main_id = profile.main_group_id if profile else None
        with one_moment():
            listing = exports.group_listing(
                self.group, filters, sort, me=self.me, main_group_id=main_id
            )
            return _list_file(listing, request.query_params, self.group.name)


class HomeExpenseExportView(CsrfProtectedAPIView):
    """The Home list (032) as a file; a guest is 401, no Home is 404."""

    @extend_schema(
        parameters=[
            *_EXPORT_LIST_PARAMS,
            views._sort_param(search.HOME_SORTS),
            OpenApiParameter("payer", int, description="a profile of this Home who paid"),
            OpenApiParameter("share_of", int, description="a profile with a share > 0 (063)"),
            OpenApiParameter("group", int, description="one group counted in this Home (063)"),
            OpenApiParameter(
                "our_paid", int, enum=[0, 1], description="1: paid by the household (063)"
            ),
        ],
        responses=_FILE,
    )
    def get(self, request):
        main_group = views._home_group(request)
        filters, _, sort = views._home_filters(request, main_group, paged=False)
        with one_moment():
            listing = exports.home_listing(
                main_group, filters, sort, viewer=require_profile(request)
            )
            return _list_file(listing, request.query_params, main_group.name)


# ---- Compare people and Year in review ----

_OVER_PARAMS = [
    OpenApiParameter("over_from", datetime.date, description="the chart's range; default `from`"),
    OpenApiParameter("over_to", datetime.date, description="the chart's range; default `to`"),
]


def _people_file(params, group, *, viewer, me: int, in_home: bool) -> HttpResponse:
    kind, separator = _file_params(params)
    date_from, date_to = views._analytics_dates(params)
    asked = views._people_params(params)
    category = asked.pop("category")
    who = {"viewer": viewer, "me": me, "in_home": in_home, **asked}
    over = (
        params_.date_param(params, "over_from", default=date_from),
        params_.date_param(params, "over_to", default=date_to),
    )
    with one_moment():
        report = people.people_report(group, date_from, date_to, **who)
        inside = None
        if category is not None:
            inside = people.people_report(group, date_from, date_to, category=category, **who)
            inside["open"] = str(category)
        chart = people.people_report(group, *over, **who)
        sheets = exports.people_sheets(report, inside, chart, asked["kind"])
    return _report_file(sheets, kind, separator, group.name, "compare")


class GroupPeopleExportView(GroupScopedView):
    @extend_schema(
        parameters=[*views._PEOPLE_PARAMS, *_OVER_PARAMS, *_FILE_PARAMS], responses=_FILE
    )
    def get(self, request, group_id):
        return _people_file(
            request.query_params,
            self.group,
            viewer=profile_of(request),
            me=self.me.id,
            in_home=False,
        )


class HomePeopleExportView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[*views._PEOPLE_PARAMS, *_OVER_PARAMS, *_FILE_PARAMS], responses=_FILE
    )
    def get(self, request):
        main_group = views._home_group(request)
        profile = require_profile(request)
        return _people_file(
            request.query_params, main_group, viewer=profile, me=profile.id, in_home=True
        )


def _year_file(params, group, *, viewer, in_home: bool) -> HttpResponse:
    kind, separator = _file_params(params)
    with one_moment():
        report = year_review.year_review(
            group, in_home=in_home, viewer=viewer, **views._year_params(params)
        )
    sheets = exports.year_sheets(report)
    return _report_file(sheets, kind, separator, group.name, f"year-{report['year']}")


class GroupYearExportView(GroupScopedView):
    @extend_schema(parameters=[*views._YEAR_PARAMS, *_FILE_PARAMS], responses=_FILE)
    def get(self, request, group_id):
        return _year_file(
            request.query_params, self.group, viewer=profile_of(request), in_home=False
        )


class HomeYearExportView(CsrfProtectedAPIView):
    @extend_schema(parameters=[*views._YEAR_PARAMS, *_FILE_PARAMS], responses=_FILE)
    def get(self, request):
        main_group = views._home_group(request)
        return _year_file(
            request.query_params, main_group, viewer=require_profile(request), in_home=True
        )
