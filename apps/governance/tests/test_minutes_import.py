from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from docx import Document

from apps.governance.models import (
    ActionItem, Committee, CommitteeMembership, DocumentReference, Meeting,
    MinutesRevision,
)


class MinutesImportTestCase(TestCase):
    def setUp(self):
        self.temp_media = TemporaryDirectory()
        self.media_settings = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.media_settings.enable()
        user_model = get_user_model()
        self.admin = user_model.objects.create_superuser("admin-import", password="safe-test-password")
        self.owner = user_model.objects.create_user(
            "alice.test", first_name="Alice", last_name="Test", password="safe-test-password",
        )
        self.committee = Committee.objects.create(name="Comité import", code="import")
        CommitteeMembership.objects.create(
            committee=self.committee, user=self.owner,
            role=CommitteeMembership.Role.MEMBER, start_date=timezone.localdate(),
        )
        self.client.force_login(self.admin)

    def tearDown(self):
        self.media_settings.disable()
        self.temp_media.cleanup()

    def _docx_upload(self):
        document = Document()
        document.add_paragraph("RÉUNION DU COMITÉ IMPORT")
        document.add_paragraph("En présentiel")
        table = document.add_table(rows=8, cols=2)
        rows = [
            "Date : 30 juillet 2026 Heure : 09:00 - 10:00",
            "Objectifs de la réunion", "Examiner le suivi des engagements",
            "Participants", "Membres du GOVERNANCE : Mme Alice Test",
            "Activités", "Le comité a examiné les engagements en cours.",
            "Décisions et actions",
        ]
        for row, value in zip(table.rows, rows):
            row.cells[0].text = value
            row.cells[1].text = value
        actions = document.add_table(rows=2, cols=2)
        actions.cell(0, 0).text = "Action"
        actions.cell(0, 1).text = "Responsable"
        actions.cell(1, 0).text = "Faire le suivi de la proposition programme partenaire"
        actions.cell(1, 1).text = "Alice Test"
        output = BytesIO()
        document.save(output)
        return SimpleUploadedFile(
            "pv-import.docx", output.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    def test_import_requires_review_then_creates_structured_records(self):
        response = self.client.post(reverse("meeting-import-minutes"), {
            "committee": self.committee.pk, "upload": self._docx_upload(),
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Vérifier l’import")
        draft = self.client.session["pv_import_draft"]
        self.assertEqual(len(draft["participants"]), 1)
        self.assertEqual(len(draft["actions"]), 1)

        starts_at = timezone.now().replace(second=0, microsecond=0)
        response = self.client.post(reverse("meeting-import-minutes"), {
            "stage": "confirm",
            "title": "Réunion importée",
            "starts_at": starts_at.strftime("%Y-%m-%dT%H:%M"),
            "ends_at": (starts_at + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
            "location": "Salle GOVERNANCE", "agenda": "Suivi", "summary": "Échanges", "conclusion": "À poursuivre",
            "actions-TOTAL_FORMS": "1", "actions-INITIAL_FORMS": "0", "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "1000",
            "actions-0-selected": "on", "actions-0-title": "Faire le suivi de la proposition programme partenaire",
            "actions-0-decision_title": "Structurer et soumettre la proposition programme partenaire",
            "actions-0-assignee": str(self.owner.pk), "actions-0-due_date": "",
        })
        meeting = Meeting.objects.get(title="Réunion importée")
        self.assertRedirects(response, reverse("meeting-minutes-preview", args=[meeting.pk]))
        self.assertEqual(meeting.status, Meeting.Status.MINUTES_DRAFT)
        self.assertEqual(meeting.participants.count(), 1)
        self.assertEqual(meeting.decisions.count(), 1)
        self.assertEqual(ActionItem.objects.filter(decision__meeting=meeting).count(), 1)
        self.assertEqual(DocumentReference.objects.filter(meeting=meeting).count(), 1)
        self.assertEqual(MinutesRevision.objects.filter(meeting=meeting).count(), 1)

    def test_minutes_content_edit_creates_revision(self):
        meeting = Meeting.objects.create(
            committee=self.committee, created_by=self.admin, title="PV modifiable",
            starts_at=timezone.now(), ends_at=timezone.now() + timedelta(hours=1),
            status=Meeting.Status.MINUTES_DRAFT,
        )
        response = self.client.post(reverse("meeting-minutes-edit", args=[meeting.pk]), {
            "agenda": "Objectif corrigé", "summary": "Échanges corrigés", "minutes_conclusion": "Conclusion validée",
        })
        self.assertRedirects(response, reverse("meeting-minutes-preview", args=[meeting.pk]))
        meeting.refresh_from_db()
        self.assertEqual(meeting.minutes_conclusion, "Conclusion validée")
        self.assertEqual(meeting.minutes_revisions.count(), 1)
