from django.urls import path

from pantry.api import meal_views, views

urlpatterns = [
    path("groups/<int:group_id>/pantry/", views.PantryView.as_view()),
    path("groups/<int:group_id>/meals/", meal_views.MealsView.as_view()),
    path("groups/<int:group_id>/meals/rounds/", meal_views.AskView.as_view()),
    path("groups/<int:group_id>/meals/rules/", meal_views.FoodRulesView.as_view()),
    path("groups/<int:group_id>/meals/plan/", meal_views.PlanView.as_view()),
    path("groups/<int:group_id>/meals/plan/<uuid:uid>/", meal_views.PlannedMealView.as_view()),
    path("groups/<int:group_id>/meals/<uuid:uid>/", meal_views.MealView.as_view()),
    path("groups/<int:group_id>/meals/<uuid:uid>/cooked", meal_views.CookedView.as_view()),
    path(
        "groups/<int:group_id>/expenses/<int:eid>/receipts/<uuid:public_id>/read",
        views.ReadReceiptView.as_view(),
    ),
    path("groups/<int:group_id>/pantry/readings/", views.ReadPhotoView.as_view()),
    path(
        "groups/<int:group_id>/pantry/readings/<uuid:uid>/confirm",
        views.ConfirmReadingView.as_view(),
    ),
    path("groups/<int:group_id>/shopping/", views.ShoppingListView.as_view()),
    path("groups/<int:group_id>/shopping/suggestions/", views.ShoppingSuggestionsView.as_view()),
    path("groups/<int:group_id>/shopping/changes/", views.ShoppingChangesView.as_view()),
]
