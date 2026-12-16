from django.urls import path

from apps.users import api_views

app_name = "users_api"

urlpatterns = [
    path("register/", api_views.RegisterAPIView.as_view(), name="register"),
    path("login/", api_views.LoginAPIView.as_view(), name="login"),
    path(
        "token/refresh/", api_views.TokenRefreshAPIView.as_view(), name="token_refresh"
    ),
    path("logout/", api_views.LogoutAPIView.as_view(), name="logout"),
    path("otp/request/", api_views.OTPRequestAPIView.as_view(), name="otp_request"),
    path("otp/verify/", api_views.OTPVerifyAPIView.as_view(), name="otp_verify"),
    path(
        "password/change/",
        api_views.PasswordChangeAPIView.as_view(),
        name="password_change",
    ),
    path("me/", api_views.MeAPIView.as_view(), name="me"),
    path("me/language/", api_views.LanguageAPIView.as_view(), name="language"),
    path("me/profile/", api_views.MeProfileAPIView.as_view(), name="me_profile"),
    path(
        "profiles/",
        api_views.StudentProfileListCreateAPIView.as_view(),
        name="profiles",
    ),
    path(
        "profiles/<int:pk>/",
        api_views.StudentProfileDetailAPIView.as_view(),
        name="profile_detail",
    ),
    path("", api_views.UserListCreateAPIView.as_view(), name="list"),
    path("<int:pk>/", api_views.UserDetailAPIView.as_view(), name="detail"),
    path(
        "<int:pk>/deactivate/",
        api_views.UserDeactivateAPIView.as_view(),
        name="deactivate",
    ),
]
