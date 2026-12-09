from django.test import TestCase
from django.urls import reverse

from .access import issue_invitation
from .models import GroupReporter, Membership, School, SchoolGroup, User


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
            "/schools/north/",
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
