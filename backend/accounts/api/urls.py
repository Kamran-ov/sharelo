from django.urls import path

from accounts.api import views

urlpatterns = [
    path("auth/register", views.RegisterView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/google", views.GoogleView.as_view()),
    path("auth/password-reset", views.PasswordResetView.as_view()),
    path("auth/password-reset/confirm", views.PasswordResetConfirmView.as_view()),
    path("auth/verify-email/send", views.VerifyEmailSendView.as_view()),
    path("auth/verify-email/confirm", views.VerifyEmailConfirmView.as_view()),
    path("me", views.MeView.as_view()),
    path("notifications", views.NotificationPrefsView.as_view()),
    path("push/subscriptions", views.PushSubscriptionView.as_view()),
]
