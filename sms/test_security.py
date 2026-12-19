import re
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from .models import AccountSecurityEvent, Membership, School, SchoolGroup, User
from .security import recovery_token

PASSWORD = "Summer-railway-834!"
NEW_PASSWORD = "Copper-drum-792-forest!"


class AccountSecurityTests(TestCase):
    def setUp(self):
        group = SchoolGroup.objects.create(slug="group", name="Group")
        self.north = School.objects.create(group=group, slug="north", name="North")
        self.south = School.objects.create(group=group, slug="south", name="South")
        self.admin = User.objects.create_user(username="admin", email="admin@example.test", password=PASSWORD)
        self.teacher = User.objects.create_user(
            username="teacher", phone="+919876543210", email="teacher@example.test", password=PASSWORD,
        )
        self.membership(self.admin, self.north, Membership.Role.ADMIN)
        self.membership(self.teacher, self.north, Membership.Role.TEACHER)
        self.membership(self.teacher, self.south, Membership.Role.TEACHER)

    def membership(self, user, school, role):
        return Membership.objects.create(user=user, school=school, role=role, activated_at=timezone.now())

    def log_in(self, contact, password=PASSWORD, **headers):
        return self.client.post(reverse("login"), {"username": contact, "password": password}, **headers)

    @override_settings(REQUIRE_ADMIN_MFA=True)
    def test_admin_enrollment_and_new_session_require_authenticator(self):
        self.assertEqual(self.log_in(self.admin.email).status_code, 302)
        workspace = reverse("workspace", args=["north"])
        verify = reverse("verify_mfa")
        self.assertRedirects(self.client.get(workspace), reverse("verify_mfa", query={"next": workspace}))
        device = TOTPDevice.objects.get(user=self.admin)
        self.assertFalse(device.confirmed)

        with (
            patch("django_otp.plugins.otp_totp.models.time.time", return_value=int(time.time())) as clock,
            patch("django_otp.oath.time", side_effect=lambda: clock.return_value),
            patch("django_otp.models.timezone.now", side_effect=lambda: datetime.fromtimestamp(clock.return_value, UTC)),
        ):
            code = f"{totp(device.bin_key):06d}"
            response = self.client.post(verify, {"code": code, "next": "https://other.example.test/"})
            self.assertRedirects(response, reverse("home"))
            self.assertEqual(self.client.get(workspace).status_code, 200)
            self.assertEqual(AccountSecurityEvent.objects.filter(action="authenticator_enrolled").count(), 1)
            self.client.logout()
            self.log_in(self.admin.email)
            self.assertContains(self.client.post(verify, {"code": code}), "recently used")
            clock.return_value += 60
            code = f"{totp(device.bin_key):06d}"
            self.assertRedirects(self.client.post(verify, {"code": code, "next": workspace}), workspace)

    @override_settings(REQUIRE_ADMIN_MFA=True)
    def test_new_privilege_requires_mfa_in_an_existing_session(self):
        self.assertEqual(self.log_in(self.teacher.phone).status_code, 302)
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.membership(self.teacher, self.south, Membership.Role.ADMIN)
        self.assertRedirects(self.client.get(reverse("home")), reverse("verify_mfa", query={"next": "/"}))

    def test_login_rate_limit_applies_across_ip_and_contact_formats(self):
        for index in range(8):
            self.assertEqual(self.log_in("98765 43210", "incorrect", REMOTE_ADDR=f"192.0.2.{index + 1}").status_code, 200)
        self.assertContains(
            self.log_in(self.teacher.phone, REMOTE_ADDR="198.51.100.1"),
            "Too many sign-in attempts", status_code=429,
        )

    @override_settings(PUBLIC_ORIGIN="https://school.example.test", REQUIRE_ADMIN_MFA=True)
    def test_email_recovery_is_single_use_and_mfa_is_preserved(self):
        TOTPDevice.objects.create(user=self.admin, name="School portal")
        request = reverse("request_recovery")
        unknown = self.client.post(request, {"contact": "absent@example.test"})
        found = self.client.post(request, {"contact": self.admin.email})
        for response in (unknown, found):
            self.assertContains(response, "Check your messages")
            self.assertContains(response, "If the contact matches an eligible account")
        url = re.search(r"https://\S+", mail.outbox[0].body).group()
        self.assertEqual(urlsplit(url).netloc, "school.example.test")
        link = urlsplit(url).path
        response = self.client.get(link)
        self.assertTrue(response.url.endswith("/set-password/"))
        self.assertRedirects(
            self.client.post(response.url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}),
            reverse("login"),
        )
        self.assertContains(self.client.get(link), "invalid, expired, or already used")
        self.assertTrue(TOTPDevice.objects.filter(user=self.admin, confirmed=True).exists())
        self.assertEqual(AccountSecurityEvent.objects.filter(action="password_reset", user=self.admin).count(), 1)
        self.assertEqual(self.log_in(self.admin.email, NEW_PASSWORD).status_code, 302)
        self.assertRedirects(self.client.get(reverse("home")), reverse("verify_mfa", query={"next": "/"}))

    @override_settings(PUBLIC_ORIGIN="https://school.example.test")
    @patch("sms.security_views.send_reset_link")
    def test_sms_recovery_is_rate_limited_and_has_an_expiring_link(self, send):
        endpoint = reverse("request_recovery")
        moment = recovery_token._now()
        with patch.object(recovery_token, "_now", return_value=moment):
            for _ in range(4):
                self.client.post(endpoint, {"contact": "98765 43210"})
        self.assertEqual(send.call_count, 3)
        channel, destination, link = send.call_args.args
        self.assertEqual((channel, destination), ("phone", self.teacher.phone))
        with patch.object(recovery_token, "_now", return_value=moment + timedelta(minutes=16)):
            self.assertContains(Client().get(urlsplit(link).path), "invalid, expired, or already used")
