from django.urls import path

from ledger.api import views

urlpatterns = [
    path("groups/", views.GroupListView.as_view()),
    path("groups/<int:group_id>/", views.GroupDetailView.as_view()),
    path("groups/<int:group_id>/link", views.LinkView.as_view()),
    path("join/<str:token>/", views.JoinView.as_view()),
    path("join/<str:token>/claim", views.ClaimView.as_view()),
    path("groups/<int:group_id>/members/", views.MemberListView.as_view()),
    path("categories/", views.CategoryListView.as_view()),
    path("groups/<int:group_id>/category-defaults/", views.CategoryDefaultsView.as_view()),
    path("groups/<int:group_id>/expenses/", views.ExpenseListView.as_view()),
    path("groups/<int:group_id>/expenses/<int:eid>/", views.ExpenseDetailView.as_view()),
    path("groups/<int:group_id>/rate/", views.RateView.as_view()),
    path("groups/<int:group_id>/balances/", views.BalancesView.as_view()),
    path("groups/<int:group_id>/summary/", views.ShareSummaryView.as_view()),
    path("groups/<int:group_id>/analytics/", views.GroupAnalyticsView.as_view()),
    path("home/analytics/", views.HomeAnalyticsView.as_view()),
    path("home/analytics/trip/<int:group_id>/", views.HomeTripAnalyticsView.as_view()),
    path("groups/<int:group_id>/budgets/", views.BudgetListView.as_view()),
    path("groups/<int:group_id>/budgets/status/", views.BudgetStatusView.as_view()),
    path("groups/<int:group_id>/budgets/<int:bid>/", views.BudgetDetailView.as_view()),
    path("groups/<int:group_id>/settlements/", views.SettlementListView.as_view()),
    path("groups/<int:group_id>/settlements/<int:sid>/", views.SettlementDetailView.as_view()),
    path("groups/<int:group_id>/move-to-home", views.MoveToHomeView.as_view()),
    path("groups/<int:group_id>/recurring/", views.RuleListView.as_view()),
    path("groups/<int:group_id>/recurring/status/", views.RecurringStatusView.as_view()),
    path("groups/<int:group_id>/recurring/<int:rid>/", views.RuleDetailView.as_view()),
    path("groups/<int:group_id>/recurring/<int:rid>/pause", views.PauseView.as_view()),
    path("groups/<int:group_id>/recurring/<int:rid>/resume", views.ResumeView.as_view()),
    path("groups/<int:group_id>/recurring/<int:rid>/skip", views.SkipView.as_view()),
]
