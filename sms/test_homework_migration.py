from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class HomeworkMigrationTests(TransactionTestCase):
    def test_homework_migration_preserves_school_enrollment_and_attendance(self):
        executor = MigrationExecutor(connection)
        previous = [("sms", "0004_attendance_academicyear_attendancechange_enrollment_and_more")]
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(self.restore_migrations, latest)
        executor.migrate(previous)
        historical = executor.loader.project_state(previous).apps

        group = historical.get_model("sms", "SchoolGroup").objects.create(slug="demo", name="Demo group")
        school = historical.get_model("sms", "School").objects.create(slug="demo", name="Demo school", group=group)
        student = historical.get_model("sms", "User").objects.create(username="student")
        membership = historical.get_model("sms", "Membership").objects.create(
            school=school, user=student, role="student",
        )
        starts_on = date(2026, 4, 1)
        ends_on = date(2027, 3, 31)
        year = historical.get_model("sms", "AcademicYear").objects.create(
            school=school, name="2026–27", starts_on=starts_on, ends_on=ends_on,
        )
        section = historical.get_model("sms", "Section").objects.create(year=year, grade="8", name="A")
        enrollment = historical.get_model("sms", "Enrollment").objects.create(
            section=section, student=membership, student_name="Demo student", starts_on=starts_on, ends_on=ends_on,
        )
        attendance = historical.get_model("sms", "Attendance").objects.create(
            enrollment=enrollment, day=starts_on, status="present",
        )
        records = [group, school, student, membership, year, section, enrollment, attendance]
        before = {
            record._meta.object_name: type(record).objects.filter(pk=record.pk).values().get()
            for record in records
        }

        upgrade = MigrationExecutor(connection)
        upgrade.migrate(latest)
        current = upgrade.loader.project_state(latest).apps
        for name, fields in before.items():
            with self.subTest(model=name):
                self.assertEqual(current.get_model("sms", name).objects.filter(pk=fields["id"]).values().get(), fields)
        self.assertFalse(current.get_model("sms", "Homework").objects.exists())

    @staticmethod
    def restore_migrations(targets):
        MigrationExecutor(connection).migrate(targets)
