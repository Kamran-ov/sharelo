from django.urls import path

from pantry.api import views

urlpatterns = [
    path("groups/<int:group_id>/pantry/", views.PantryView.as_view()),
    path("groups/<int:group_id>/shopping/", views.ShoppingListView.as_view()),
    path("groups/<int:group_id>/shopping/suggestions/", views.ShoppingSuggestionsView.as_view()),
    path("groups/<int:group_id>/shopping/changes/", views.ShoppingChangesView.as_view()),
]
