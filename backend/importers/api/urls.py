from django.urls import path

from importers.api import splitwise_api_views as swapi
from importers.api import views

urlpatterns = [
    path("groups/<int:group_id>/bank-imports/", views.BankImportListView.as_view()),
    path(
        "groups/<int:group_id>/bank-imports/<int:batch_id>/",
        views.BankImportDetailView.as_view(),
    ),
    path("bank-formats/", views.BankFormatListView.as_view()),
    path("bank-formats/sniff", views.BankFormatSniffView.as_view()),
    path("bank-formats/preview", views.BankFormatPreviewView.as_view()),
    path("bank-formats/<int:format_id>/", views.BankFormatDetailView.as_view()),
    path("bank-formats/<int:format_id>/remap", views.BankFormatRemapView.as_view()),
    path("groups/<int:group_id>/bank-rows/", views.ReviewListView.as_view()),
    path("groups/<int:group_id>/bank-rows/<int:row_id>/resolve", views.ResolveView.as_view()),
    path("groups/<int:group_id>/bank-rows/<int:row_id>/undo", views.UndoView.as_view()),
    path("groups/<int:group_id>/bank-rows/<int:row_id>/link", views.LinkView.as_view()),
    path("groups/<int:group_id>/bank-rows/<int:row_id>/split", views.SplitView.as_view()),
    path("groups/<int:group_id>/bank-rows/<int:row_id>/merge", views.MergeView.as_view()),
    path(
        "groups/<int:group_id>/bank-rows/<int:row_id>/link-targets",
        views.LinkTargetsView.as_view(),
    ),
    path(
        "groups/<int:group_id>/bank-rows/resolve-suggested",
        views.ResolveSuggestedView.as_view(),
    ),
    path("groups/<int:group_id>/bank-rows/drafts", views.DraftsView.as_view()),
    path("account/own-names/", views.OwnAccountNameListView.as_view()),
    path("account/own-names/<int:name_id>/", views.OwnAccountNameDetailView.as_view()),
    path("groups/<int:group_id>/bank-rows/resolve-chosen", views.ResolveChosenView.as_view()),
    path("groups/<int:group_id>/shop-rules/", views.ShopRuleListView.as_view()),
    path("groups/<int:group_id>/shop-rules/<int:rule_id>/", views.ShopRuleDetailView.as_view()),
    path("groups/<int:group_id>/merchants/", views.MerchantListView.as_view()),
    path("groups/<int:group_id>/merchants/<int:merchant_id>/", views.MerchantDetailView.as_view()),
    path(
        "groups/<int:group_id>/merchants/<int:merchant_id>/make-rule",
        views.MerchantMakeRuleView.as_view(),
    ),
    path("groups/<int:group_id>/splitwise-csv/preview", views.SplitwiseCsvPreviewView.as_view()),
    path("groups/<int:group_id>/splitwise-csv/import", views.SplitwiseCsvImportView.as_view()),
    path("splitwise/groups/", swapi.SplitwiseGroupsView.as_view()),
    path("splitwise/stats/", swapi.SplitwiseStatsView.as_view()),
    path("splitwise/preview/", swapi.SplitwisePreviewView.as_view()),
    path("splitwise/import/", swapi.SplitwiseImportView.as_view()),
    path("splitwise/people/", swapi.SplitwisePeopleView.as_view()),
]
