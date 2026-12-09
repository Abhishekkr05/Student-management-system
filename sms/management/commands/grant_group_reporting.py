from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from sms.identity import contact_lookup
from sms.models import GroupReporter, SchoolGroup, User


class Command(BaseCommand):
    help = "Grant an existing account access to aggregate reporting for one school group."

    def add_arguments(self, parser):
        parser.add_argument("group_slug")
        parser.add_argument("contact")

    def handle(self, group_slug, contact, **options):
        try:
            group = SchoolGroup.objects.get(slug=group_slug)
            user = User.objects.get(is_active=True, **contact_lookup(contact))
        except (SchoolGroup.DoesNotExist, User.DoesNotExist, ValidationError) as error:
            raise CommandError("An active account and an existing school group are required.") from error
        if not user.has_usable_password():
            raise CommandError("The account must be activated first.")
        GroupReporter.objects.get_or_create(group=group, user=user)
        self.stdout.write(self.style.SUCCESS("Group reporting granted."))
