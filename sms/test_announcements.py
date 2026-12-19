from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AcademicYear, Announcement, Enrollment, Membership, School, SchoolGroup, Section, User


class AnnouncementTests(TestCase):
    def setUp(self):
        group = SchoolGroup.objects.create(name="Group", slug="group")
        self.school = School.objects.create(name="North", group=group, slug="north")
        self.day = datetime(2026, 12, 19, 19, tzinfo=UTC)
        local_day = self.day.date() + timedelta(days=1)
        year = AcademicYear.objects.create(school=self.school, name="Year", starts_on=local_day, ends_on=local_day)
        self.section = Section.objects.create(year=year, grade="8", name="A")
        self.teacher = self.member("teacher", Membership.Role.TEACHER)
        self.admin = self.member("admin", Membership.Role.ADMIN)
        self.student = self.member("student", Membership.Role.STUDENT)
        self.other_student = self.member("other", Membership.Role.STUDENT)
        self.section.teachers.add(self.teacher)
        Enrollment.objects.create(
            student=self.student, student_name="Student", section=self.section, starts_on=local_day, ends_on=local_day,
        )
        self.create = reverse("announcement_create", args=["north"])
        self.announcements = reverse("announcements", args=["north"])

    def member(self, name, role):
        user = User.objects.create_user(username=name, email=f"{name}@example.test")
        return Membership.objects.create(
            user=user, school=self.school, role=role, activated_at=timezone.now(),
        )

    def test_scheduled_section_notice_uses_school_timezone_and_limits_audience(self):
        self.client.force_login(self.teacher.user)
        data = {"title": "Science fair", "body": "Bring your project", "publish_at": "2026-12-20T00:30"}
        self.assertContains(self.client.post(self.create, data), "This field is required.")
        self.assertRedirects(self.client.post(self.create, {**data, "section": self.section.pk}), self.announcements)
        notice = Announcement.objects.get()
        self.assertEqual(notice.publish_at, self.day)

        self.client.force_login(self.student.user)
        with patch("sms.announcements.now", return_value=self.day - timedelta(minutes=1)):
            self.assertNotContains(self.client.get(self.announcements), notice.title)
        with patch("sms.announcements.now", return_value=self.day):
            self.assertContains(self.client.get(self.announcements), notice.title)
            self.client.force_login(self.other_student.user)
            self.assertNotContains(self.client.get(self.announcements), notice.title)
            self.assertEqual(self.client.post(self.create, data).status_code, 404)

    def test_role_audience_is_restricted(self):
        self.client.force_login(self.admin.user)
        self.assertRedirects(self.client.post(self.create, {
            "title": "Staff meeting", "body": "Meet in the library.", "audience_role": Membership.Role.TEACHER,
        }), self.announcements)
        self.client.force_login(self.student.user)
        self.assertNotContains(self.client.get(self.announcements), "Staff meeting")
        self.client.force_login(self.teacher.user)
        self.assertContains(self.client.get(self.announcements), "Staff meeting")
