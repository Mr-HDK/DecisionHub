from datetime import timedelta
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.governance.models import ActionItem, Committee, CommitteeMembership, Decision, Meeting, ProjectOpportunity


class PhaseOneTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.media_override = self.settings(MEDIA_ROOT=self.temp_media.name)
        self.media_override.enable()
        User = get_user_model()
        self.admin = User.objects.create_superuser("admin", "admin@example.org", "safe-test-password")
        self.secretary = User.objects.create_user("secretary", password="safe-test-password")
        self.viewer = User.objects.create_user("viewer", password="safe-test-password")
        self.outsider = User.objects.create_user("outsider", password="safe-test-password")
        self.governance = Committee.objects.create(name="Comité GOVERNANCE", code="governance")
        self.other = Committee.objects.create(name="Autre comité", code="autre")
        today = timezone.localdate()
        CommitteeMembership.objects.create(committee=self.governance, user=self.secretary, role="secretary", start_date=today)
        CommitteeMembership.objects.create(committee=self.governance, user=self.viewer, role="viewer", start_date=today)

    def tearDown(self):
        self.media_override.disable()
        self.temp_media.cleanup()
        super().tearDown()

    def test_health_and_readiness_are_public(self):
        self.assertEqual(self.client.get(reverse("health")).json()["status"], "ok")
        self.assertEqual(self.client.get(reverse("readiness")).json()["status"], "ready")

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("committee-list"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('committee-list')}")

    def test_user_only_lists_their_committees(self):
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("committee-list"))
        self.assertContains(response, "Comité GOVERNANCE")
        self.assertNotContains(response, "Autre comité")

    def test_cross_committee_detail_is_denied(self):
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("committee-detail", args=[self.other.code]))
        self.assertEqual(response.status_code, 403)

    def test_viewer_cannot_add_member(self):
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("membership-create", args=[self.governance.code]))
        self.assertEqual(response.status_code, 403)

    def test_secretary_can_add_member_to_own_committee(self):
        self.client.force_login(self.secretary)
        response = self.client.post(reverse("membership-create", args=[self.governance.code]), {
            "user": self.outsider.pk, "role": "member", "start_date": timezone.localdate(), "is_active": "on",
        })
        self.assertRedirects(response, reverse("committee-detail", args=[self.governance.code]))
        self.assertTrue(CommitteeMembership.objects.filter(committee=self.governance, user=self.outsider).exists())

    def test_only_superuser_can_create_committee(self):
        self.client.force_login(self.secretary)
        self.assertEqual(self.client.get(reverse("committee-create")).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("committee-create"), {"name": "Comité régional", "code": "regional", "description": "Suivi", "is_active": "on"})
        self.assertRedirects(response, reverse("committee-detail", args=["regional"]))

    def test_invalid_meeting_time_is_rejected(self):
        start = timezone.now()
        meeting = Meeting(committee=self.governance, title="Réunion invalide", starts_at=start, ends_at=start - timedelta(hours=1), created_by=self.admin)
        with self.assertRaises(ValidationError):
            meeting.full_clean()

    def test_blocked_action_requires_reason(self):
        start = timezone.now()
        meeting = Meeting.objects.create(committee=self.governance, title="Réunion", starts_at=start, ends_at=start + timedelta(hours=1), created_by=self.admin)
        decision = Decision.objects.create(committee=self.governance, meeting=meeting, title="Décision", description="Description", decision_date=timezone.localdate())
        action = ActionItem(decision=decision, title="Action", assignee=self.secretary, status="blocked")
        with self.assertRaises(ValidationError):
            action.full_clean()

    def test_phase_two_core_journey(self):
        self.client.force_login(self.secretary)
        start = timezone.now().replace(second=0, microsecond=0) + timedelta(days=10)
        end = start + timedelta(hours=2)
        response = self.client.post(reverse("meeting-create"), {
            "committee": self.governance.pk, "title": "Comité de financement",
            "starts_at": start.strftime("%Y-%m-%dT%H:%M"), "ends_at": end.strftime("%Y-%m-%dT%H:%M"),
            "location": "Salle du Conseil", "agenda": "1. Opportunités\n2. Décisions", "summary": "", "status": "planned",
        })
        meeting = Meeting.objects.get(title="Comité de financement")
        self.assertRedirects(response, reverse("meeting-detail", args=[meeting.pk]))

        response = self.client.post(reverse("project-create"), {
            "committee": self.governance.pk, "title": "Résilience régionale", "description": "Programme multi-pays",
            "country": "Tunisie", "funder": "Fonds climat", "estimated_budget": "2500000.00", "currency": "EUR",
            "deadline": (timezone.localdate() + timedelta(days=60)).isoformat(), "owner": self.secretary.pk,
            "priority": 1, "progress": 15, "next_action": "Finaliser la note", "status": "study",
        })
        self.assertEqual(response.status_code, 302)
        project = ProjectOpportunity.objects.get(title="Résilience régionale")
        response = self.client.post(reverse("meeting-projects-update", args=[meeting.pk]), {"projects": [project.pk]})
        self.assertRedirects(response, reverse("meeting-detail", args=[meeting.pk]))
        self.assertEqual(meeting.meeting_projects.get().project, project)

        response = self.client.post(reverse("decision-create", args=[meeting.pk]), {
            "title": "Soumettre la note conceptuelle", "description": "Valider puis transmettre au bailleur.",
            "project": project.pk, "decision_date": timezone.localdate().isoformat(), "follow_up_owner": self.secretary.pk,
            "expected_result": "Note transmise", "priority": 1, "status": "open",
        })
        self.assertRedirects(response, reverse("meeting-detail", args=[meeting.pk]))
        decision = Decision.objects.get(title="Soumettre la note conceptuelle")

        due_date = timezone.localdate() + timedelta(days=14)
        response = self.client.post(reverse("action-create", args=[decision.pk]), {
            "title": "Consolider les annexes", "description": "Réunir les annexes pays.", "assignee": self.secretary.pk,
            "start_date": timezone.localdate().isoformat(), "due_date": due_date.isoformat(), "priority": 1,
            "progress": 0, "status": "todo", "blocking_reason": "",
        })
        action = ActionItem.objects.get(title="Consolider les annexes")
        self.assertRedirects(response, reverse("action-detail", args=[action.pk]))

        response = self.client.post(reverse("action-update", args=[action.pk]), {
            "comment": "Première consolidation terminée.", "new_status": "in_progress", "new_progress": 40,
            "blocking_reason": "",
        })
        self.assertRedirects(response, reverse("action-detail", args=[action.pk]))
        action.refresh_from_db()
        self.assertEqual((action.status, action.progress), ("in_progress", 40))
        self.assertEqual(action.progress_updates.count(), 1)

        upload = SimpleUploadedFile("note.pdf", b"%PDF-1.4\n% test", content_type="application/pdf")
        response = self.client.post(reverse("meeting-document-upload", args=[meeting.pk]), {
            "title": "Note préparatoire", "description": "Version de travail", "category": "preparatoire", "upload": upload,
        })
        self.assertRedirects(response, reverse("meeting-detail", args=[meeting.pk]))
        document = meeting.documents.get(title="Note préparatoire")
        self.assertNotEqual(document.local_file.name.split("/")[-1], "note.pdf")
        download = self.client.get(reverse("document-download", args=[document.pk]))
        self.assertEqual(download.status_code, 200)
        download.close()

        export = self.client.get(reverse("action-export-csv"))
        self.assertEqual(export.status_code, 200)
        self.assertIn("Consolider les annexes", export.content.decode("utf-8-sig"))

    def test_document_download_is_isolated_by_committee(self):
        start = timezone.now()
        meeting = Meeting.objects.create(committee=self.governance, title="Réunion documentaire", starts_at=start, ends_at=start + timedelta(hours=1), created_by=self.secretary)
        self.client.force_login(self.secretary)
        upload = SimpleUploadedFile("preuve.pdf", b"%PDF-1.4", content_type="application/pdf")
        self.client.post(reverse("meeting-document-upload", args=[meeting.pk]), {"title": "Preuve", "category": "preuve", "description": "", "upload": upload})
        document = meeting.documents.get()
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("document-download", args=[document.pk])).status_code, 403)
