from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.views.i18n import set_language

from . import views
from .forms import ContactLoginForm

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", LoginView.as_view(template_name="sms/login.html", authentication_form=ContactLoginForm), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("language/", set_language, name="set_language"),
    path("schools/<slug:slug>/", views.workspace, name="workspace"),
    path("schools/<slug:slug>/invite/", views.invite, name="invite"),
    path("schools/<slug:slug>/memberships/<int:membership_id>/deactivate/", views.deactivate, name="deactivate"),
    path("activate/<str:token>/", views.activate, name="activate"),
    path("groups/<slug:slug>/", views.group_report, name="group_report"),
]
