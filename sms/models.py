import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    email = models.EmailField(unique=True, null=True, blank=True)
    phone = models.CharField(max_length=16, unique=True, null=True, blank=True)


class SchoolGroup(models.Model):
    name = models.CharField(max_length=150)
    slug = models.SlugField(unique=True)


class School(models.Model):
    name = models.CharField(max_length=150)
    slug = models.SlugField(unique=True)
    group = models.ForeignKey(SchoolGroup, on_delete=models.PROTECT, related_name="schools")
    is_active = models.BooleanField(default=True)
    currency = models.CharField(max_length=3, default="INR")
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")


class Membership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "School administrator"
        TEACHER = "teacher", "Teacher"
        STUDENT = "student", "Student"
        FINANCE = "finance", "Finance staff"
        OFFICE = "office", "Office staff"
        GUARDIAN = "guardian", "Parent or guardian"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.CharField(max_length=12, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    activated_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["school", "user", "role"], name="unique_school_user_role",
        )]


class GroupReporter(models.Model):
    group = models.ForeignKey(SchoolGroup, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["group", "user"], name="unique_group_reporter",
        )]


class Invitation(models.Model):
    membership = models.ForeignKey(Membership, on_delete=models.PROTECT)
    token_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)


class AuditEvent(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    target_id = models.PositiveBigIntegerField()
    occurred_at = models.DateTimeField(auto_now_add=True)


def new_username():
    return uuid.uuid4().hex


class IdentityCard(models.Model):
    class Layout(models.TextChoices):
        CLASSIC = "classic", "Classic"
        MODERN = "modern", "Modern"
        PORTRAIT = "portrait", "Portrait"

    class Color(models.TextChoices):
        TEAL = "teal", "Teal"
        NAVY = "navy", "Navy"
        INDIGO = "indigo", "Indigo"
        PLUM = "plum", "Plum"
        RUST = "rust", "Rust"
        CHARCOAL = "charcoal", "Charcoal"

    class HolderType(models.TextChoices):
        STUDENT = "student", "Student"
        TEACHER = "teacher", "Teacher"
        STAFF = "staff", "Staff"

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="identity_cards")
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    holder_name = models.CharField(max_length=100)
    holder_type = models.CharField(max_length=10, choices=HolderType.choices, default=HolderType.STUDENT)
    identifier = models.CharField(max_length=32, verbose_name="ID number")
    detail = models.CharField(max_length=80, blank=True, verbose_name="Class or department")
    valid_until = models.DateField(null=True, blank=True)
    layout = models.CharField(max_length=10, choices=Layout.choices, default=Layout.CLASSIC)
    color = models.CharField(max_length=10, choices=Color.choices, default=Color.TEAL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "holder_type", "identifier"], name="unique_school_identity_card",
            ),
        ]


class AcademicYear(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="academic_years")
    name = models.CharField(max_length=40)
    starts_on = models.DateField()
    ends_on = models.DateField()

    class Meta:
        ordering = ["-starts_on", "name"]
        constraints = [
            models.UniqueConstraint(fields=["school", "name"], name="unique_school_year_name"),
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="valid_academic_year_dates"),
        ]

    def __str__(self):
        return self.name


class Section(models.Model):
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="sections")
    grade = models.CharField(max_length=30)
    name = models.CharField(max_length=30)
    teachers = models.ManyToManyField(Membership, through="SectionTeacher", related_name="teaching_sections")

    class Meta:
        ordering = ["-year__starts_on", "grade", "name"]
        constraints = [
            models.UniqueConstraint(fields=["year", "grade", "name"], name="unique_year_grade_section"),
        ]

    def __str__(self):
        return f"{self.grade} / {self.name} ({self.year})"


class SectionTeacher(models.Model):
    section = models.ForeignKey(Section, on_delete=models.CASCADE)
    teacher = models.ForeignKey(Membership, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["section", "teacher"], name="unique_section_teacher"),
        ]


class Enrollment(models.Model):
    section = models.ForeignKey(Section, on_delete=models.PROTECT, related_name="enrollments")
    student = models.ForeignKey(Membership, on_delete=models.PROTECT, related_name="enrollments")
    student_name = models.CharField(max_length=100)
    starts_on = models.DateField()
    ends_on = models.DateField(help_text="Last day in this section, inclusive.")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "starts_on"], name="unique_student_enrollment_start"),
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="valid_enrollment_dates"),
        ]


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"
        EXCUSED = "excused", "Excused"

    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="attendance")
    day = models.DateField()
    status = models.CharField(max_length=8, choices=Status.choices)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "day"], name="unique_daily_attendance"),
        ]


class AttendanceChange(models.Model):
    attendance = models.ForeignKey(Attendance, on_delete=models.PROTECT, related_name="changes")
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    previous_status = models.CharField(max_length=8, choices=Attendance.Status.choices, blank=True)
    status = models.CharField(max_length=8, choices=Attendance.Status.choices)
    reason = models.CharField(max_length=240, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-pk"]


class Homework(models.Model):
    section = models.ForeignKey(Section, on_delete=models.PROTECT, related_name="homework")
    author = models.ForeignKey(User, on_delete=models.PROTECT, related_name="authored_homework")
    title = models.CharField(max_length=120)
    instructions = models.TextField(max_length=6000)
    due_on = models.DateField()
    published_on = models.DateField(null=True, blank=True, editable=False)
    version = models.PositiveIntegerField(default=1, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_on", "-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(published_on__isnull=True) | models.Q(due_on__gte=models.F("published_on")),
                name="homework_due_after_publication",
            ),
        ]


class SecurityAttempt(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    expires_at = models.DateTimeField(db_index=True)
    count = models.PositiveIntegerField(default=0)


class AccountSecurityEvent(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    occurred_at = models.DateTimeField(auto_now_add=True)


class Term(models.Model):
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="terms")
    name = models.CharField(max_length=40)
    starts_on = models.DateField()
    ends_on = models.DateField()
    timetable_published_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["-year__starts_on", "starts_on", "name"]
        constraints = [
            models.UniqueConstraint(fields=["year", "name"], name="unique_year_term_name"),
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="valid_term_dates"),
        ]

    def __str__(self):
        return f"{self.year} · {self.name}"


class Subject(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="subjects")
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=80)

    class Meta:
        ordering = ["name", "code"]
        constraints = [models.UniqueConstraint(fields=["school", "code"], name="unique_school_subject_code")]

    def __str__(self):
        return f"{self.name} ({self.code})"


class TimetableSlot(models.Model):
    WEEKDAYS = (
        (1, "Monday"), (2, "Tuesday"), (3, "Wednesday"), (4, "Thursday"),
        (5, "Friday"), (6, "Saturday"), (7, "Sunday"),
    )

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="slots")
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    teacher = models.ForeignKey(Membership, on_delete=models.PROTECT)
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    room = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["weekday", "starts_at", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="valid_timetable_period"),
            models.CheckConstraint(condition=models.Q(weekday__gte=1, weekday__lte=7), name="valid_timetable_weekday"),
        ]


class HomeworkAttachment(models.Model):
    homework = models.OneToOneField(Homework, on_delete=models.CASCADE, related_name="attachment")
    filename = models.CharField(max_length=120)
    content = models.BinaryField()


class Announcement(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT)
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT, null=True, blank=True)
    audience_role = models.CharField(max_length=12, choices=Membership.Role.choices, blank=True)
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=6000)
    publish_at = models.DateTimeField()

    class Meta:
        ordering = ["-publish_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(section__isnull=True) | models.Q(audience_role=""),
                name="announcement_has_one_audience",
            ),
        ]
        indexes = [models.Index(fields=["school", "publish_at"])]


class GradingScale(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="grading_scales")
    name = models.CharField(max_length=60)
    bands = models.JSONField()

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="unique_school_grading_scale")]

    def __str__(self):
        return self.name

    def grade_for(self, points, maximum):
        return next(
            band["grade"] for band in self.bands
            if points * 100 >= maximum * Decimal(band["minimum"])
        )


class Assessment(models.Model):
    term = models.ForeignKey(Term, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    teacher = models.ForeignKey(Membership, on_delete=models.PROTECT)
    scale = models.ForeignKey(GradingScale, on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    held_on = models.DateField()
    max_marks = models.DecimalField(max_digits=7, decimal_places=2)
    draft_version = models.PositiveIntegerField(default=0, editable=False)
    published_at = models.DateTimeField(null=True, editable=False)
    published_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, editable=False, related_name="published_assessments",
    )

    class Meta:
        ordering = ["-held_on", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(max_marks__gt=0), name="positive_assessment_maximum"),
            models.UniqueConstraint(
                fields=["term", "section", "subject", "title", "held_on"], name="unique_assessment",
            ),
        ]


class AssessmentMark(models.Model):
    class Status(models.TextChoices):
        SCORED = "scored", "Scored"
        ABSENT = "absent", "Absent"
        EXEMPT = "exempt", "Exempt"

    assessment = models.ForeignKey(Assessment, on_delete=models.PROTECT, related_name="marks")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="marks")
    status = models.CharField(max_length=8, choices=Status.choices)
    points = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["assessment", "enrollment"], name="unique_assessment_enrollment_mark"),
            models.CheckConstraint(
                condition=models.Q(status="scored", points__isnull=False, points__gte=0)
                | models.Q(status__in=["absent", "exempt"], points__isnull=True),
                name="valid_assessment_mark",
            ),
        ]

    @property
    def grade(self):
        return self.assessment.scale.grade_for(self.points, self.assessment.max_marks) if self.points is not None else ""


class GradeCorrection(models.Model):
    class Decision(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    mark = models.ForeignKey(AssessmentMark, on_delete=models.PROTECT, related_name="corrections")
    previous_status = models.CharField(max_length=8, choices=AssessmentMark.Status.choices)
    previous_points = models.DecimalField(max_digits=7, decimal_places=2, null=True)
    new_status = models.CharField(max_length=8, choices=AssessmentMark.Status.choices)
    new_points = models.DecimalField(max_digits=7, decimal_places=2, null=True)
    reason = models.CharField(max_length=240)
    requested_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="requested_grade_corrections")
    requested_at = models.DateTimeField(auto_now_add=True)
    decision = models.CharField(max_length=8, choices=Decision.choices, default=Decision.PENDING)
    reviewed_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, related_name="reviewed_grade_corrections",
    )
    reviewed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-requested_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["mark"], condition=models.Q(decision="pending"), name="one_pending_grade_correction",
            ),
        ]
