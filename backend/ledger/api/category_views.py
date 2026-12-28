"""Household categories API (058): the tree, create, change, merge. Rules in
`ledger/services/categories.py`; these views only parse and answer."""

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from accounts.services.access import require_member
from ledger.api import serializers as sz
from ledger.api.access import profile_of, require_profile
from ledger.errors import LedgerError
from ledger.models import Category, Group
from ledger.services import categories
from sharelo import params as params_


def _household(request) -> int | None:
    return categories.household_of(profile_of(request))


def _category(request, cid: int) -> Category:
    """A category the caller's household can see; anything else is the same 404."""
    category = (
        Category.objects.filter(pk=cid)
        .filter(categories.visible_q(_household(request)))
        .select_related("parent")
        .first()
    )
    if category is None:
        raise LedgerError("not_found")
    return category


class CategoryListView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[
            OpenApiParameter(
                "group", int, description="also label the categories this group's rows use"
            )
        ],
        responses=sz.CategoryTreeSerializer(many=True),
    )
    def get(self, request):
        group = None
        group_id = params_.int_param(request.query_params, "group", min_value=0)
        if group_id is not None:
            group = Group.objects.filter(pk=group_id).first()
            if group is None:
                raise LedgerError("not_found")
            require_member(request, group)
        return Response([n.as_dict() for n in categories.tree(_household(request), group)])

    @extend_schema(request=sz.CategoryCreateSerializer, responses={201: sz.CategoryNodeSerializer})
    def post(self, request):
        profile = require_profile(request)
        body = sz.CategoryCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        created = categories.create_category(
            categories.household_of(profile),
            d["name"],
            d.get("parent"),
            d.get("icon", ""),
            d.get("color", ""),
        )
        return Response(categories.node_of(profile.main_group_id, created), status=201)


class CategoryDetailView(CsrfProtectedAPIView):
    @extend_schema(request=sz.CategoryPatchSerializer, responses=sz.CategoryNodeSerializer)
    def patch(self, request, cid):
        profile = require_profile(request)
        category = _category(request, cid)
        body = sz.CategoryPatchSerializer(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        if not body.validated_data:
            raise LedgerError("invalid_request", "nothing to change")
        household = categories.household_of(profile)
        updated = categories.update_category(household, category, dict(body.validated_data))
        return Response(categories.node_of(household, updated))


class CategoryMergeView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[OpenApiParameter("into", int, required=True)],
        responses=sz.MergePreviewSerializer,
    )
    def get(self, request, cid):
        profile = require_profile(request)
        source = _category(request, cid)
        into = params_.int_param(request.query_params, "into", min_value=0)
        if into is None:
            raise LedgerError("invalid_parameter", "into: required")
        target = _category(request, into)
        preview = categories.merge_preview(
            categories.household_of(profile), source, target, viewer=profile
        )
        return Response(sz.MergePreviewSerializer(preview).data)

    @extend_schema(request=sz.MergeRequestSerializer, responses=sz.MergeResultSerializer)
    def post(self, request, cid):
        profile = require_profile(request)
        source = _category(request, cid)
        body = sz.MergeRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        target = _category(request, body.validated_data["into"])
        result = categories.merge(
            categories.household_of(profile),
            source,
            target,
            body.validated_data["expected_expenses"],
            viewer=profile,
        )
        return Response(sz.MergeResultSerializer(result).data)
