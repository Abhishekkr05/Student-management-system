from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_slug
from django.db import transaction
from django.urls import reverse

from sms.access import issue_invitation
from sms.models import Membership, School, SchoolGroup


class Command(BaseCommand):
    help = "Create a school and issue its first administrator a one-time invitation."

    def add_arguments(self, parser):
        parser.add_argument("school_slug")
        parser.add_argument("school_name")
        parser.add_argument("admin_contact")
        parser.add_argument("--group-slug")
        parser.add_argument("--group-name")

    @transaction.atomic
    def handle(self, school_slug, school_name, admin_contact, group_slug, group_name, **options):
        group_slug = group_slug or school_slug
        try:
            validate_slug(school_slug)
            validate_slug(group_slug)
            if School.objects.filter(slug=school_slug).exists():
                raise CommandError("This school slug already exists.")
            group, _ = SchoolGroup.objects.get_or_create(
                slug=group_slug, defaults={"name": group_name or school_name},
            )
            school = School.objects.create(slug=school_slug, name=school_name, group=group)
            token = issue_invitation(school, admin_contact, Membership.Role.ADMIN)
        except ValidationError as error:
            raise CommandError("; ".join(error.messages)) from error
        self.stdout.write(reverse("activate", args=[token]))
