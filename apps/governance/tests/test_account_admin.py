from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.governance.models import ActionItem, Committee, CommitteeMembership, Decision, Meeting


class AccountAdministrationTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser("admin@example.org", "admin@example.org", "Admin-test-2026!")
        self.secretary = User.objects.create_user("alex.martin", password="Secretary-test-2026!")
        self.committee = Committee.objects.create(name="Comité GOVERNANCE", code="governance")
        CommitteeMembership.objects.create(
            committee=self.committee,
            user=self.secretary,
            role=CommitteeMembership.Role.SECRETARY,
            start_date=timezone.localdate(),
        )

    def test_only_superuser_can_open_account_administration(self):
        self.client.force_login(self.secretary)
        self.assertEqual(self.client.get(reverse("account-list")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("account-list")), "Gestion des comptes")

    def test_admin_can_create_update_and_delete_an_account(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("account-create"), {
            "username": "sam.diallo",
            "email": "sam@example.org",
            "first_name": "Sam",
            "last_name": "NJEH",
            "committee": self.committee.pk,
            "role": CommitteeMembership.Role.MEMBER,
            "password1": "C0def!River-7942",
            "password2": "C0def!River-7942",
            "is_active": "on",
        })
        self.assertRedirects(response, reverse("account-list"))
        account = get_user_model().objects.get(username="sam.diallo")
        self.assertTrue(account.check_password("C0def!River-7942"))
        self.assertEqual(account.committee_memberships.get().role, CommitteeMembership.Role.MEMBER)

        response = self.client.post(reverse("account-update", args=[account.pk]), {
            "username": "sam.diallo",
            "email": "sam.diallo@example.org",
            "first_name": "Sam",
            "last_name": "NJEH",
            "committee": self.committee.pk,
            "role": CommitteeMembership.Role.VIEWER,
            "password1": "",
            "password2": "",
        })
        self.assertRedirects(response, reverse("account-list"))
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertEqual(account.email, "sam.diallo@example.org")
        self.assertEqual(account.committee_memberships.get().role, CommitteeMembership.Role.VIEWER)

        response = self.client.post(reverse("account-delete", args=[account.pk]))
        self.assertRedirects(response, reverse("account-list"))
        self.assertFalse(get_user_model().objects.filter(pk=account.pk).exists())

    def test_admin_cannot_delete_own_account(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("account-delete", args=[self.admin.pk]))
        self.assertRedirects(response, reverse("account-list"))
        self.assertTrue(get_user_model().objects.filter(pk=self.admin.pk).exists())

    def test_progress_update_records_history_and_completion_rules(self):
        starts = timezone.now()
        meeting = Meeting.objects.create(
            committee=self.committee,
            title="Réunion",
            starts_at=starts,
            ends_at=starts + timedelta(hours=1),
            created_by=self.secretary,
        )
        decision = Decision.objects.create(
            committee=self.committee,
            meeting=meeting,
            title="Décision",
            description="Suivi",
            decision_date=timezone.localdate(),
        )
        action = ActionItem.objects.create(
            decision=decision,
            title="Action",
            assignee=self.secretary,
        )
        self.client.force_login(self.secretary)
        response = self.client.post(reverse("action-update", args=[action.pk]), {
            "comment": "Livrable finalisé.",
            "new_status": ActionItem.Status.DONE,
            "new_progress": 80,
            "blocking_reason": "",
        })
        self.assertRedirects(response, reverse("action-detail", args=[action.pk]))
        action.refresh_from_db()
        self.assertEqual(action.progress, 100)
        self.assertIsNotNone(action.completed_at)

        self.client.post(reverse("action-update", args=[action.pk]), {
            "comment": "Correction complémentaire demandée.",
            "new_status": ActionItem.Status.IN_PROGRESS,
            "new_progress": 90,
            "blocking_reason": "",
        })
        action.refresh_from_db()
        self.assertEqual(action.progress_updates.count(), 2)
        self.assertIsNone(action.completed_at)

    def test_progress_update_accepts_an_empty_comment(self):
        starts = timezone.now()
        meeting = Meeting.objects.create(
            committee=self.committee,
            title="Réunion sans commentaire",
            starts_at=starts,
            ends_at=starts + timedelta(hours=1),
            created_by=self.secretary,
        )
        decision = Decision.objects.create(
            committee=self.committee,
            meeting=meeting,
            title="Décision sans commentaire",
            description="Suivi",
            decision_date=timezone.localdate(),
        )
        action = ActionItem.objects.create(decision=decision, title="Action sans commentaire", assignee=self.secretary)
        self.client.force_login(self.secretary)
        response = self.client.post(reverse("action-update", args=[action.pk]), {
            "comment": "",
            "new_status": ActionItem.Status.IN_PROGRESS,
            "new_progress": 20,
            "blocking_reason": "",
        })
        self.assertRedirects(response, reverse("action-detail", args=[action.pk]))
        self.assertEqual(action.progress_updates.get().comment, "")
