from django.urls import path

from pantry.api import views

urlpatterns = [
    path("groups/<int:group_id>/pantry/", views.PantryView.as_view()),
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
