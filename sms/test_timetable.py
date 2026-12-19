from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AcademicYear, Enrollment, Membership, School, SchoolGroup, Section, Subject, Term, TimetableSlot, User


class TimetableTests(TestCase):
    def setUp(self):
        group = SchoolGroup.objects.create(name="Group", slug="group")
        school = School.objects.create(name="North", slug="north", group=group)
        year = AcademicYear.objects.create(
            school=school, name="2026–27", starts_on=date(2026, 4, 1), ends_on=date(2027, 3, 31),
        )
        self.term = Term.objects.create(year=year, name="Term 1", starts_on=year.starts_on, ends_on=year.ends_on)
        self.section = Section.objects.create(year=year, grade="8", name="A")
        self.other_section = Section.objects.create(year=year, grade="8", name="B")
        self.subject = Subject.objects.create(school=school, code="MATH", name="Mathematics")
        self.admin = self.member(school, "admin", Membership.Role.ADMIN)
        self.teacher = self.member(school, "teacher", Membership.Role.TEACHER)
        self.other_teacher = self.member(school, "other-teacher", Membership.Role.TEACHER)
        self.student = self.member(school, "student", Membership.Role.STUDENT)
        self.other_student = self.member(school, "other-student", Membership.Role.STUDENT)
        self.section.teachers.add(self.teacher, self.other_teacher)
        self.other_section.teachers.add(self.teacher, self.other_teacher)
        for member, section in ((self.student, self.section), (self.other_student, self.other_section)):
            Enrollment.objects.create(student=member, student_name="Student", section=section,
                                      starts_on=year.starts_on, ends_on=year.ends_on)
        self.client.force_login(self.admin.user)

    def member(self, school, username, role):
        user = User.objects.create_user(username=username, email=f"{username}@example.test")
        return Membership.objects.create(
            school=school, user=user, role=role, activated_at=timezone.now(),
        )

    def payload(self, **updates):
        return {
            "section": self.section.pk, "subject": self.subject.pk, "teacher": self.teacher.pk,
            "weekday": 1, "starts_at": "09:00", "ends_at": "10:00", "room": "Lab 1", **updates,
        }

    def test_conflicts_publication_and_student_visibility(self):
        edit = reverse("timetable_slot_create", args=["north", self.term.pk])
        self.assertEqual(self.client.post(edit, self.payload()).status_code, 302)
        self.assertContains(self.client.post(edit, self.payload(section=self.other_section.pk)), "Teacher conflict")
        self.assertContains(self.client.post(edit, self.payload(teacher=self.other_teacher.pk)), "Section conflict")
        self.assertContains(self.client.post(edit, self.payload(
            section=self.other_section.pk, teacher=self.other_teacher.pk, room="LAB  1",
        )), "Room conflict")

        schedule = reverse("timetable", args=["north"], query={"day": "2026-04-06"})
        publish = reverse("timetable_publish", args=["north", self.term.pk])
        self.client.force_login(self.student.user)
        self.assertNotContains(self.client.get(schedule), "Mathematics")
        self.assertEqual(self.client.post(publish).status_code, 404)
        self.client.force_login(self.admin.user)
        self.assertEqual(self.client.post(publish).status_code, 302)
        self.assertEqual(self.client.post(publish).status_code, 302)
        self.assertEqual(self.client.post(edit, self.payload()).status_code, 404)
        self.client.force_login(self.student.user)
        self.assertContains(self.client.get(schedule), "Mathematics")
        self.client.force_login(self.other_student.user)
        self.assertNotContains(self.client.get(schedule), "Mathematics")

    def test_publish_revalidates_teacher_and_draft_conflicts(self):
        edit = reverse("timetable_slot_create", args=["north", self.term.pk])
        self.assertEqual(self.client.post(edit, self.payload()).status_code, 302)
        publish = reverse("timetable_publish", args=["north", self.term.pk])
        slot = TimetableSlot.objects.get()
        slot.pk = None
        slot.save(force_insert=True)
        self.assertContains(self.client.post(publish), "teacher conflict", status_code=400)
        slot.delete()
        self.section.teachers.remove(self.teacher)
        self.assertContains(self.client.post(publish), "active teacher assigned", status_code=400)
