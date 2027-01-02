from django.urls import path

from ai.api import views

urlpatterns = [path("ai/consent", views.ConsentView.as_view())]
