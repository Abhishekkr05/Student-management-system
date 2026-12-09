import uuid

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
