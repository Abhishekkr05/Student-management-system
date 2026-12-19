from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    AcademicYear, Assessment, AssessmentMark, AuditEvent, Enrollment, GradeCorrection,
    GradingScale, Membership, School, SchoolGroup, Section, Subject, Term, User,
)


class ExamWorkflowTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        group = SchoolGroup.objects.create(name="Group", slug="group")
        self.school = School.objects.create(group=group, name="North", slug="north")
        self.foreign = School.objects.create(group=group, name="South", slug="south")
        start, end = self.today - timedelta(days=5), self.today + timedelta(days=30)
        year = AcademicYear.objects.create(school=self.school, name="Year", starts_on=start, ends_on=end)
        self.term = Term.objects.create(year=year, name="Term 1", starts_on=start, ends_on=end)
        self.section = Section.objects.create(year=year, grade="8", name="A")
        self.other_section = Section.objects.create(year=year, grade="8", name="B")
        self.subject = Subject.objects.create(school=self.school, name="Mathematics", code="MATH")
        self.teacher = self.member("teacher", Membership.Role.TEACHER)
        self.other_teacher = self.member("other-teacher", Membership.Role.TEACHER)
        self.admin = self.member("admin", Membership.Role.ADMIN)
        self.student = self.member("student", Membership.Role.STUDENT)
        self.second_student = self.member("second", Membership.Role.STUDENT)
        self.unenrolled = self.member("unenrolled", Membership.Role.STUDENT)
        self.section.teachers.add(self.teacher, self.other_teacher)
        self.first = self.enroll(self.student, "Alice", start, end)
        self.second = self.enroll(self.second_student, "Bob", start, end)
        self.later = self.enroll(self.unenrolled, "Charlie", self.today + timedelta(days=1), end)
        self.client.force_login(self.admin.user)
        self.assertEqual(self.client.post(self.url("scale_create"), {
            "name": "Standard", "thresholds": "80 A\n50 B\n0 C",
        }).status_code, 302)
        self.scale = GradingScale.objects.get()
        self.assertEqual(self.client.post(self.url("exam_create"), self.assessment_data()).status_code, 302)
        self.exam = Assessment.objects.get()
        self.detail = self.url("exam_detail", self.exam.pk)
        self.publish = self.url("exam_publish", self.exam.pk)

    def member(self, username, role, school=None):
        user = User.objects.create_user(username=username, email=f"{username}@example.test")
        return Membership.objects.create(
            school=school or self.school, user=user, role=role, activated_at=timezone.now(),
        )

    def enroll(self, member, name, start, end):
        return Enrollment.objects.create(
            student=member, student_name=name, section=self.section, starts_on=start, ends_on=end,
        )

    def url(self, name, *args):
        return reverse(name, args=["north", *args])

    def assessment_data(self, **values):
        return {
            "title": "Fractions", "term": self.term.pk, "section": self.section.pk, "subject": self.subject.pk,
            "teacher": self.teacher.pk, "held_on": self.today, "max_marks": "50", "scale": self.scale.pk, **values,
        }

    def mark_url(self, enrollment):
        return self.url("exam_mark", self.exam.pk, enrollment.pk)

    def publish_marks(self):
        self.client.force_login(self.teacher.user)
        self.assertEqual(self.client.post(self.mark_url(self.first), {
            "status": "scored", "points": "40", "version": 0,
        }).status_code, 302)
        self.assertEqual(self.client.post(self.mark_url(self.second), {
            "status": "absent", "version": 0,
        }).status_code, 302)
        self.assertRedirects(self.client.post(self.publish, {"version": "2"}), self.detail)
        self.exam.refresh_from_db()
        self.assertIsNotNone(self.exam.published_at)

    def test_assessment_setup_rejects_foreign_subject_and_wrong_assignment(self):
        foreign = Subject.objects.create(school=self.foreign, code="SCI", name="Science")
        self.assertContains(self.client.post(self.url("exam_create"), self.assessment_data(
            subject=foreign.pk,
        )), "Select a valid choice")
        self.assertContains(self.client.post(self.url("exam_create"), self.assessment_data(
            section=self.other_section.pk,
        )), "Choose a teacher assigned")
        self.assertContains(self.client.post(self.url("scale_create"), {
            "name": "Missing zero", "thresholds": "80 A",
        }), "starting at 0 percent")
        self.client.force_login(self.other_teacher.user)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.client.get(self.url("exam_create")).status_code, 404)

    def test_draft_validation_review_and_private_term_report(self):
        report = self.url("report_card", self.term.pk, self.student.pk)
        self.client.force_login(self.student.user)
        self.assertEqual(self.client.get(report).status_code, 404)
        self.assertEqual(self.client.get(self.detail).status_code, 404)

        self.client.force_login(self.teacher.user)
        self.assertContains(self.client.get(self.detail), "0 of 2 students marked")
        self.assertNotContains(self.client.get(self.detail), "Charlie")
        self.assertEqual(self.client.get(self.mark_url(self.later)).status_code, 404)
        for status, points in [("scored", "51"), ("scored", "-1"), ("exempt", "1")]:
            self.assertEqual(self.client.post(self.mark_url(self.first), {
                "status": status, "points": points, "version": 0,
            }).status_code, 200)
        self.assertContains(self.client.post(self.publish, {"version": "0"}, follow=True), "every student")
        self.publish_marks()
        self.assertRedirects(self.client.post(self.publish, {"version": "2"}), self.detail)
        self.assertEqual(AuditEvent.objects.filter(action="assessment_published").count(), 1)

        self.client.force_login(self.student.user)
        self.assertContains(self.client.get(self.url("report_cards")), "Term 1")
        response = self.client.get(report)
        self.assertContains(response, "40.00 / 50.00")
        self.assertContains(response, "<td>A</td>", html=True)
        self.assertNotContains(response, "Bob")
        self.assertEqual(self.client.get(self.url("report_card", self.term.pk, self.second_student.pk)).status_code, 404)
        self.client.force_login(self.second_student.user)
        self.assertContains(self.client.get(self.url("report_card", self.term.pk, self.second_student.pk)), "Absent")

    def test_zero_exempt_and_stale_review(self):
        self.client.force_login(self.teacher.user)
        self.client.post(self.mark_url(self.first), {"status": "scored", "points": "0", "version": 0})
        self.client.post(self.mark_url(self.second), {"status": "exempt", "version": 0})
        self.assertContains(self.client.get(self.detail), ">0.00<")
        self.assertContains(self.client.post(self.publish, {"version": "1"}, follow=True), "Marks changed")
        self.assertEqual(self.client.post(self.publish, {"version": "2"}).status_code, 302)
        self.client.force_login(self.second_student.user)
        self.assertContains(self.client.get(self.url("report_card", self.term.pk, self.second_student.pk)), "Exempt")

    def test_published_correction_requires_independent_approval_and_keeps_history(self):
        self.publish_marks()
        mark_url = self.mark_url(self.first)
        data = {"status": "scored", "points": "35", "version": 1, "reason": "Rechecked the original paper"}
        self.assertContains(self.client.post(mark_url, {**data, "reason": ""}), "This field is required.")
        self.assertRedirects(self.client.post(mark_url, data), mark_url)
        correction = GradeCorrection.objects.get()
        review = self.url("review_grade_correction", self.exam.pk, correction.pk)
        self.assertEqual(self.client.post(review, {"decision": "approved"}).status_code, 404)
        report = self.url("report_card", self.term.pk, self.student.pk)
        self.client.force_login(self.student.user)
        self.assertContains(self.client.get(report), "40.00 / 50.00")
        self.assertNotContains(self.client.get(report), data["reason"])

        self.client.force_login(self.admin.user)
        self.assertContains(self.client.get(self.url("exams")), "Pending corrections")
        self.assertRedirects(self.client.post(review, {"decision": "approved"}), mark_url)
        self.assertRedirects(self.client.post(review, {"decision": "approved"}), mark_url)
        correction.refresh_from_db()
        self.assertEqual(correction.previous_points, 40)
        self.assertEqual(correction.new_points, 35)
        self.assertEqual(correction.requested_by, self.teacher.user)
        self.assertEqual(correction.reviewed_by, self.admin.user)
        self.assertIsNotNone(correction.reviewed_at)
        self.assertEqual(AssessmentMark.objects.get(enrollment=self.first).version, 2)
        self.assertEqual(AuditEvent.objects.filter(action="grade_correction_approved").count(), 1)
        self.client.force_login(self.student.user)
        self.assertContains(self.client.get(report), "35.00 / 50.00")
        self.assertContains(self.client.get(report), "<td>B</td>", html=True)

    def test_admin_can_reassign_draft_after_marks_and_foreign_branch_cannot_open_it(self):
        self.client.force_login(self.teacher.user)
        self.client.post(self.mark_url(self.first), {"status": "scored", "points": "35", "version": 0})
        self.client.force_login(self.admin.user)
        edit = self.url("exam_edit", self.exam.pk)
        self.assertEqual(self.client.post(edit, {
            "teacher": self.other_teacher.pk, "version": 1, "max_marks": "10",
        }).status_code, 302)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.teacher, self.other_teacher)
        self.assertEqual(self.exam.max_marks, 50)
        self.assertEqual(AssessmentMark.objects.get(enrollment=self.first).points, 35)
        Membership.objects.create(
            school=self.foreign, user=self.admin.user, role=Membership.Role.ADMIN, activated_at=timezone.now(),
        )
        self.assertEqual(self.client.get(reverse("exam_detail", args=["south", self.exam.pk])).status_code, 404)
        self.client.force_login(self.teacher.user)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.client.force_login(self.other_teacher.user)
        self.assertContains(self.client.get(self.detail), "35.00")

    def test_an_administrator_cannot_approve_their_own_request(self):
        self.publish_marks()
        self.client.force_login(self.admin.user)
        mark_url = self.mark_url(self.first)
        self.assertRedirects(self.client.post(mark_url, {
            "status": "scored", "points": "35", "version": 1, "reason": "Correction requested by administrator",
        }), mark_url)
        correction = GradeCorrection.objects.get()
        review = self.url("review_grade_correction", self.exam.pk, correction.pk)
        self.assertEqual(self.client.post(review, {"decision": "approved"}).status_code, 404)
        reviewer = self.member("reviewer", Membership.Role.ADMIN)
        self.client.force_login(reviewer.user)
        self.assertRedirects(self.client.post(review, {"decision": "rejected"}), mark_url)
        self.assertEqual(AssessmentMark.objects.get(enrollment=self.first).points, 40)
        correction.refresh_from_db()
        self.assertEqual(correction.decision, GradeCorrection.Decision.REJECTED)
        self.assertEqual(correction.reviewed_by, reviewer.user)
