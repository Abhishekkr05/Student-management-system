from django.test import TestCase
from django.urls import reverse

from .access import issue_invitation
from .models import GroupReporter, IdentityCard, Membership, School, SchoolGroup, User


PASSWORD = "Quiet-tamarind-sunset-409!"


class AccessTests(TestCase):
    def setUp(self):
        self.group = SchoolGroup.objects.create(name="Vidyā Schools", slug="vidya")
        self.north = School.objects.create(name="North", slug="north", group=self.group)
        self.south = School.objects.create(name="South", slug="south", group=self.group)
        unrelated = SchoolGroup.objects.create(name="Unrelated Group", slug="unrelated")
        self.west = School.objects.create(name="West", slug="west", group=unrelated)
        self.admin = self.activate(self.north, "admin@example.test", Membership.Role.ADMIN)

    def activate(self, school, contact, role):
        token = issue_invitation(school, contact, role)
        path = reverse("activate", args=[token])
        response = self.client.post(path, {"new_password1": PASSWORD, "new_password2": PASSWORD})
        self.assertRedirects(response, reverse("login"))
        self.assertEqual(self.client.get(path).status_code, 404)
        return Membership.objects.get(school=school, role=role).user

    def test_phone_sign_in_and_branch_switch_require_active_memberships(self):
        teacher = self.activate(self.north, "98765 43210", Membership.Role.TEACHER)
        self.assertTrue(self.client.login(username="9876543210", password=PASSWORD))
        self.assertContains(self.client.get("/schools/north/"), "Teacher")
        self.assertEqual(self.client.get("/schools/south/").status_code, 404)
        token = issue_invitation(self.south, "+919876543210", Membership.Role.TEACHER)
        path = reverse("activate", args=[token])

        self.client.logout()
        self.assertContains(self.client.post(path, {"new_password1": "ignored"}), "Sign in")
        self.client.force_login(self.admin)
        self.assertContains(self.client.post(path), "Sign in")
        self.client.force_login(teacher)
        self.assertRedirects(self.client.post(path), reverse("home"))
        self.assertContains(self.client.get("/schools/south/"), "Teacher")
        self.assertEqual(self.client.get("/schools/west/").status_code, 404)

        self.client.force_login(self.admin)
        membership = Membership.objects.get(user=teacher, school=self.north)
        foreign = Membership.objects.get(user=teacher, school=self.south)
        self.assertEqual(self.client.post(f"/schools/north/memberships/{foreign.pk}/deactivate/").status_code, 404)
        stale = issue_invitation(self.north, "9876543210", Membership.Role.TEACHER)
        self.assertRedirects(
            self.client.post(f"/schools/north/memberships/{membership.pk}/deactivate/"),
            "/schools/north/accounts/",
        )
        self.client.force_login(teacher)
        self.assertEqual(self.client.get(reverse("activate", args=[stale])).status_code, 404)
        self.assertEqual(self.client.get("/schools/north/").status_code, 404)
        self.assertEqual(self.client.get("/schools/south/").status_code, 200)

    def test_school_admin_can_invite_only_to_own_school_without_admin_role(self):
        self.client.force_login(self.admin)
        payload = {"contact": "student@example.test", "role": Membership.Role.STUDENT}
        self.assertEqual(self.client.post("/schools/south/invite/", payload).status_code, 404)
        self.assertEqual(self.client.post("/schools/north/invite/", {
            **payload, "role": Membership.Role.ADMIN,
        }).status_code, 400)
        self.assertContains(self.client.post("/schools/north/invite/", payload), "Activation link")
        student = User.objects.get(email="student@example.test")
        self.client.force_login(student)
        self.assertEqual(self.client.get("/schools/north/").status_code, 404)
        self.assertEqual(self.client.post("/schools/north/invite/", payload).status_code, 404)

    def test_reporting_requires_a_separate_grant_and_excludes_foreign_groups(self):
        self.activate(self.north, "student@example.test", Membership.Role.STUDENT)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/groups/vidya/").status_code, 404)
        GroupReporter.objects.create(group=self.group, user=self.admin)
        response = self.client.get("/groups/vidya/")
        self.assertEqual({row.slug: row.student_count for row in response.context["schools"]}, {
            "north": 1, "south": 0,
        })
        self.assertNotContains(response, "student@example.test")
        self.assertEqual(self.client.get("/groups/unrelated/").status_code, 404)

    def test_cards_can_be_created_edited_and_printed_only_by_allowed_roles(self):
        self.client.force_login(self.admin)
        create = reverse("card_create", args=[self.north.slug])
        payload = {
            "holder_name": "Anaya Sharma", "identifier": "2026-004",
            "holder_type": "student", "layout": "portrait", "color": "indigo",
            "detail": "Class 8 A", "valid_until": "2027-03-31",
        }
        self.assertContains(self.client.get(create), "Live preview")
        response = self.client.post(create, payload)
        card = IdentityCard.objects.get(school=self.north)
        detail = reverse("card_detail", args=[self.north.slug, card.public_id])
        self.assertRedirects(response, detail)
        rendered = self.client.get(detail)
        self.assertContains(rendered, 'data-layout="portrait" data-color="indigo"')
        self.assertContains(rendered, "Print or save PDF")
        self.assertContains(self.client.post(create, payload), "already exists")
        self.assertEqual(IdentityCard.objects.count(), 1)
        edit = reverse("card_edit", args=[self.north.slug, card.public_id])
        self.assertContains(self.client.get(edit), 'value="2027-03-31"')
        self.assertRedirects(self.client.post(edit, {**payload, "color": "rust"}), detail)
        card.refresh_from_db()
        self.assertEqual(card.color, "rust")

        # The admin belongs to both branches, but the URL must match the card's school.
        Membership.objects.create(
            school=self.south, user=self.admin, role=Membership.Role.ADMIN,
            activated_at=card.created_at,
        )
        foreign = reverse("card_detail", args=[self.south.slug, card.public_id])
        self.assertEqual(self.client.get(foreign).status_code, 404)
        self.assertEqual(self.client.post(reverse("card_edit", args=[self.south.slug, card.public_id]), payload).status_code, 404)

        self.client.logout()
        student = self.activate(self.north, "student@example.test", Membership.Role.STUDENT)
        self.client.force_login(student)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.post(create, payload).status_code, 404)

    def test_separate_modules_respect_role_and_branch_permissions(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/schools/north/"), "Academic setup")
        self.assertContains(self.client.get("/schools/north/modules/students/"), "Search by email")
        self.assertContains(self.client.get("/schools/north/modules/reports/"), "Active accounts by role")
        self.assertEqual(self.client.get("/schools/south/modules/reports/").status_code, 404)
        self.client.logout()
        teacher = self.activate(self.north, "teacher@example.test", Membership.Role.TEACHER)
        self.client.force_login(teacher)
        self.assertContains(self.client.get("/schools/north/modules/attendance/"), "Attendance")
        self.assertEqual(self.client.get("/schools/north/modules/students/").status_code, 404)
        self.assertEqual(self.client.get("/schools/north/accounts/").status_code, 404)
