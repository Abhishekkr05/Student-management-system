from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AcademicYear, Attendance, Enrollment, Membership, School, SchoolGroup, Section, User


class AcademicWorkflowTests(TestCase):
    def setUp(self):
        group = SchoolGroup.objects.create(name="Schools", slug="schools")
        self.school = School.objects.create(name="North", slug="north", group=group)
        self.foreign = School.objects.create(name="South", slug="south", group=group)
        self.today = timezone.localdate()
        self.start = self.today - timedelta(days=10)
        self.end = self.today + timedelta(days=10)
        self.admin = self.account("admin", Membership.Role.ADMIN)
        self.teacher = self.account("teacher", Membership.Role.TEACHER)
        self.student = self.account("student", Membership.Role.STUDENT)
        self.other_student = self.account("other-student", Membership.Role.STUDENT)

    def account(self, username, role, school=None):
        user = User.objects.create_user(username=username, email=f"{username}@example.test")
        return Membership.objects.create(
            user=user, school=school or self.school, role=role, activated_at=timezone.now(),
        )

    def setup_url(self, operation):
        return reverse("academic_edit", args=[self.school.slug, operation])

    def create_section(self):
        self.client.force_login(self.admin.user)
        self.assertRedirects(self.client.post(self.setup_url("year"), {
            "name": "Pilot year", "starts_on": self.start, "ends_on": self.end,
        }), reverse("academic_setup", args=[self.school.slug]))
        year = AcademicYear.objects.get(school=self.school)
        self.assertRedirects(self.client.post(self.setup_url("section"), {
            "year": year.pk, "grade": "Class 8", "name": "A",
        }), reverse("academic_setup", args=[self.school.slug]))
        return Section.objects.get(year=year)

    def enroll(self, student, section, name, start=None):
        return self.client.post(self.setup_url("enrollment"), {
            "student": student.pk, "section": section.pk, "student_name": name,
            "starts_on": start or self.start, "ends_on": self.end,
        })

    def test_setup_rejects_foreign_memberships_and_overlapping_enrollment(self):
        section = self.create_section()
        foreign_teacher = self.account("foreign-teacher", Membership.Role.TEACHER, self.foreign)
        response = self.client.post(self.setup_url("teacher"), {"section": section.pk, "teacher": foreign_teacher.pk})
        self.assertContains(response, "Select a valid choice")
        self.assertFalse(section.teachers.exists())
        self.assertRedirects(self.enroll(self.student, section, "Student One"), reverse("academic_setup", args=["north"]))
        self.assertContains(self.enroll(self.student, section, "Student One", self.today), "already has an enrollment")
        self.assertEqual(Enrollment.objects.count(), 1)

    def test_attendance_permissions_dates_audit_and_student_history(self):
        section = self.create_section()
        self.enroll(self.student, section, "Student One")
        self.enroll(self.other_student, section, "Other Student", self.today + timedelta(days=1))
        enrollment = Enrollment.objects.get(student=self.student)
        register = reverse("attendance_register", args=["north", section.pk], query={"day": self.today})
        entry = reverse("attendance_entry", args=["north", section.pk, enrollment.pk], query={"day": self.today})
        self.client.force_login(self.teacher.user)
        self.assertEqual(self.client.get(register).status_code, 404)

        self.client.force_login(self.admin.user)
        self.assertRedirects(self.client.post(self.setup_url("teacher"), {
            "section": section.pk, "teacher": self.teacher.pk,
        }), reverse("academic_setup", args=["north"]))
        self.client.force_login(self.teacher.user)
        response = self.client.get(register)
        self.assertContains(response, "Student One")
        self.assertNotContains(response, "Other Student")
        self.assertRedirects(self.client.post(entry, {"status": "present", "version": 0}), register)
        self.assertRedirects(self.client.post(entry, {"status": "present", "version": 0}), register)
        self.assertContains(self.client.post(entry, {"status": "late", "version": 0}), "Someone changed this record")
        self.assertContains(self.client.post(entry, {"status": "late", "version": 1}), "reason for the correction")
        self.assertRedirects(self.client.post(entry, {"status": "late", "version": 1, "reason": "Bus arrived late"}), register)
        record = Attendance.objects.get()
        self.assertEqual(record.status, Attendance.Status.LATE)
        self.assertEqual(list(record.changes.values_list("previous_status", "status", "reason")), [
            ("present", "late", "Bus arrived late"), ("", "present", ""),
        ])

        self.client.force_login(self.student.user)
        history = reverse("attendance", args=["north"])
        self.assertContains(self.client.get(history), "Late")
        self.assertNotContains(self.client.get(history), "Bus arrived late")
        self.assertEqual(self.client.get(entry).status_code, 404)
        self.client.force_login(self.other_student.user)
        self.assertContains(self.client.get(history), "No attendance has been recorded for you")
