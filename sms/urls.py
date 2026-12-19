from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.i18n import set_language

from . import academic_views, homework_views, school_views, security_views, timetable, views

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", security_views.ThrottledLoginView.as_view(), name="login"),
    path("login/authenticator/", security_views.verify_mfa, name="verify_mfa"),
    path("account/recovery/", security_views.request_recovery, name="request_recovery"),
    path("account/recovery/<uidb64>/<token>/", security_views.AccountResetView.as_view(), name="reset_password"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("language/", set_language, name="set_language"),
    path("schools/<slug:slug>/", views.workspace, name="workspace"),
    path("schools/<slug:slug>/accounts/", views.accounts, name="accounts"),
    path("schools/<slug:slug>/id-cards/", school_views.module_page, {"key": "id-cards"}, name="card_list"),
    path("schools/<slug:slug>/id-cards/new/", school_views.card_editor, name="card_create"),
    path("schools/<slug:slug>/id-cards/<uuid:card_id>/", school_views.card_detail, name="card_detail"),
    path("schools/<slug:slug>/id-cards/<uuid:card_id>/edit/", school_views.card_editor, name="card_edit"),
    path("schools/<slug:slug>/modules/academic-setup/", academic_views.academic_setup, name="academic_setup"),
    path("schools/<slug:slug>/modules/academic-setup/enrollments/<int:enrollment_id>/change/", academic_views.enrollment_change, name="enrollment_change"),
    path("schools/<slug:slug>/modules/academic-setup/<slug:operation>/", academic_views.academic_setup, name="academic_edit"),
    path("schools/<slug:slug>/modules/attendance/", academic_views.attendance_page, name="attendance"),
    path("schools/<slug:slug>/modules/attendance/<int:section_id>/", academic_views.attendance_register, name="attendance_register"),
    path("schools/<slug:slug>/modules/attendance/<int:section_id>/<int:enrollment_id>/", academic_views.attendance_register, name="attendance_entry"),
    path("schools/<slug:slug>/modules/homework/", homework_views.homework_list, name="homework"),
    path("schools/<slug:slug>/modules/homework/new/", homework_views.homework_editor, name="homework_create"),
    path("schools/<slug:slug>/modules/homework/<int:homework_id>/", homework_views.homework_detail, name="homework_detail"),
    path("schools/<slug:slug>/modules/homework/<int:homework_id>/edit/", homework_views.homework_editor, name="homework_edit"),
    path("schools/<slug:slug>/modules/homework/<int:homework_id>/publish/", homework_views.homework_publish, name="homework_publish"),
    path("schools/<slug:slug>/modules/timetable/", timetable.timetable, name="timetable"),
    path("schools/<slug:slug>/modules/timetable/<int:term_id>/", timetable.timetable_term, name="timetable_term"),
    path("schools/<slug:slug>/modules/timetable/<int:term_id>/periods/new/", timetable.timetable_editor, name="timetable_slot_create"),
    path("schools/<slug:slug>/modules/timetable/<int:term_id>/periods/<int:slot_id>/", timetable.timetable_editor, name="timetable_slot_edit"),
    path("schools/<slug:slug>/modules/timetable/<int:term_id>/publish/", timetable.timetable_publish, name="timetable_publish"),
    path("schools/<slug:slug>/modules/<slug:key>/", school_views.module_page, name="school_module"),
    path("schools/<slug:slug>/invite/", views.invite, name="invite"),
    path("schools/<slug:slug>/memberships/<int:membership_id>/deactivate/", views.deactivate, name="deactivate"),
    path("activate/<str:token>/", views.activate, name="activate"),
    path("groups/<slug:slug>/", views.group_report, name="group_report"),
]
