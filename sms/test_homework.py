from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AcademicYear, AuditEvent, Enrollment, Homework, Membership, School, SchoolGroup, Section, User


class HomeworkTests(TestCase):
    def setUp(self):
        today = timezone.localdate()
        self.today = today
        group = SchoolGroup.objects.create(slug="group", name="Group")
        self.school = School.objects.create(group=group, slug="north", name="North")
        self.other_school = School.objects.create(group=group, slug="south", name="South")
        year = AcademicYear.objects.create(
            school=self.school, name="Year", starts_on=today - timedelta(days=5), ends_on=today + timedelta(days=30),
        )
        other_year = AcademicYear.objects.create(
            school=self.other_school, name="Year", starts_on=year.starts_on, ends_on=year.ends_on,
        )
        self.section = Section.objects.create(year=year, grade="8", name="A")
        self.other_section = Section.objects.create(year=year, grade="8", name="B")
        self.foreign_section = Section.objects.create(year=other_year, grade="8", name="A")
        self.teacher = self.member("teacher", Membership.Role.TEACHER)
        self.colleague = self.member("colleague", Membership.Role.TEACHER)
        self.student = self.member("student", Membership.Role.STUDENT)
        self.other_student = self.member("other", Membership.Role.STUDENT)
        self.future_student = self.member("future", Membership.Role.STUDENT)
        self.section.teachers.add(self.teacher, self.colleague)
        self.other_section.teachers.add(self.colleague)
        for student, section, starts_on in (
            (self.student, self.section, today),
            (self.other_student, self.other_section, today),
            (self.future_student, self.section, today + timedelta(days=1)),
        ):
            Enrollment.objects.create(
                section=section, student=student, student_name=student.user.username,
                starts_on=starts_on, ends_on=year.ends_on,
            )

    def member(self, name, role):
        user = User.objects.create_user(username=name, email=f"{name}@example.test")
        return Membership.objects.create(
            user=user, school=self.school, role=role, activated_at=timezone.now(),
        )

    def url(self, name, *args):
        return reverse(name, args=[self.school.slug, *args])

    def payload(self, **updates):
        return {
            "section": self.section.pk, "title": "Fractions practice",
            "instructions": "Solve problems 1–5.", "due_on": self.today + timedelta(days=2),
            "version": 0, **updates,
        }

    def test_teacher_scope_and_student_visibility(self):
        self.client.force_login(self.teacher.user)
        for section in [self.foreign_section, self.other_section]:
            self.assertContains(
                self.client.post(self.url("homework_create"), self.payload(section=section.pk)),
                "Select a valid choice",
            )
        self.client.post(self.url("homework_create"), self.payload())
        assignment = Homework.objects.get()
        detail = self.url("homework_detail", assignment.pk)
        publish = self.url("homework_publish", assignment.pk)

        for member in [self.student, self.colleague]:
            self.client.force_login(member.user)
            self.assertEqual(self.client.get(detail).status_code, 404)
            self.assertEqual(self.client.post(publish, {"version": 1}).status_code, 404)

        self.client.force_login(self.teacher.user)
        self.assertRedirects(self.client.post(publish, {"version": 1}), detail)
        self.assertRedirects(self.client.post(publish, {"version": 1}), detail)
        self.assertEqual(AuditEvent.objects.filter(action="homework_published").count(), 1)
        self.assertEqual(self.client.get(self.url("homework_edit", assignment.pk)).status_code, 404)
        self.assertEqual(self.client.get(reverse("homework_detail", args=["south", assignment.pk])).status_code, 404)

        self.client.force_login(self.student.user)
        self.assertContains(self.client.get(self.url("homework")), "Fractions practice")
        self.assertContains(self.client.get(detail), "Solve problems")
        for member in [self.other_student, self.future_student]:
            self.client.force_login(member.user)
            self.assertNotContains(self.client.get(self.url("homework")), "Fractions practice")
            self.assertEqual(self.client.get(detail).status_code, 404)

    def test_edit_and_publish_reject_stale_drafts_and_bad_dates(self):
        self.client.force_login(self.teacher.user)
        self.assertContains(
            self.client.post(self.url("homework_create"), self.payload(due_on=self.today + timedelta(days=31))),
            "within the section",
        )
        self.client.post(self.url("homework_create"), self.payload(due_on=self.today - timedelta(days=1)))
        assignment = Homework.objects.get()
        publish = self.url("homework_publish", assignment.pk)
        response = self.client.post(publish, {"version": 1}, follow=True)
        self.assertContains(response, "on or before the due date")
        edit = self.url("homework_edit", assignment.pk)
        self.assertEqual(self.client.post(edit, self.payload(version=1)).status_code, 302)
        self.assertContains(self.client.post(edit, self.payload(version=1)), "Reload the page")
        self.assertContains(self.client.post(publish, {"version": 1}, follow=True), "Review the latest version")
        assignment.refresh_from_db()
        self.assertIsNone(assignment.published_on)
        self.assertEqual(assignment.version, 2)
        self.assertEqual(self.client.post(publish, {"version": 2}).status_code, 302)

    def test_office_staff_only_read_published_homework_in_their_branch(self):
        office = self.member("office", Membership.Role.OFFICE)
        Membership.objects.create(
            user=office.user, school=self.other_school, role=Membership.Role.OFFICE,
            activated_at=timezone.now(),
        )
        assignment = Homework.objects.create(
            section=self.section, author=self.teacher.user, title="Branch homework",
            instructions="Show your work.", due_on=self.today,
        )
        detail = self.url("homework_detail", assignment.pk)
        self.client.force_login(office.user)
        self.assertNotContains(self.client.get(self.url("homework")), assignment.title)
        self.assertEqual(self.client.get(detail).status_code, 404)

        assignment.published_on = self.today
        assignment.save(update_fields=["published_on"])
        self.assertContains(self.client.get(detail), assignment.title)
        self.assertEqual(self.client.get(reverse("homework_detail", args=["south", assignment.pk])).status_code, 404)
        self.assertEqual(self.client.get(self.url("homework_edit", assignment.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("homework_publish", assignment.pk), {"version": 1}).status_code, 404)

        office.is_active = False
        office.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_pdf_download_inherits_draft_and_published_permissions(self):
        self.client.force_login(self.teacher.user)
        create = self.url("homework_create")
        response = self.client.post(create, self.payload(
            attachment=SimpleUploadedFile("notes.pdf", b"not a PDF"),
        ))
        self.assertContains(response, "Choose a PDF file.")
        pdf = b"%PDF-1.7\nSynthetic assignment"
        self.assertEqual(self.client.post(create, self.payload(
            attachment=SimpleUploadedFile("notes.pdf", pdf),
        )).status_code, 302)
        assignment = Homework.objects.get()
        download = self.url("homework_download", assignment.pk)
        self.assertEqual(self.client.get(download).content, pdf)
        self.client.force_login(self.student.user)
        self.assertEqual(self.client.get(download).status_code, 404)
        self.client.force_login(self.teacher.user)
        self.client.post(self.url("homework_publish", assignment.pk), {"version": 1})
        self.client.force_login(self.student.user)
        response = self.client.get(download)
        self.assertEqual(response.content, pdf)
        self.assertTrue(response.headers["Content-Disposition"].startswith("attachment;"))
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.client.force_login(self.other_student.user)
        self.assertEqual(self.client.get(download).status_code, 404)
