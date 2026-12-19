from django.core.management.base import BaseCommand
from django.utils import timezone

from sms.models import SecurityAttempt


class Command(BaseCommand):
    help = "Delete expired authentication rate-limit counters."

    def handle(self, *args, **options):
        count, _ = SecurityAttempt.objects.filter(expires_at__lte=timezone.now()).delete()
        self.stdout.write(f"Removed {count} expired counters.")
