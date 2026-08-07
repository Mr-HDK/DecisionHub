from datetime import timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.governance.models import (
    ActionItem, Committee, CommitteeMembership, Decision, DocumentReference,
    Meeting, MeetingParticipant, ProjectOpportunity,
)


class PhaseTwoCompletionTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.secretary = User.objects.create_user("phase2-secretary", first_name="Nadia", password="test-password")
        self.viewer = User.objects.create_user("phase2-viewer", password="test-password")
        self.outsider = User.objects.create_user("phase2-outsider", password="test-password")
        self.committee = Committee.objects.create(name="Comité Phase 2", code="phase2")
        today = timezone.localdate()
        CommitteeMembership.objects.create(committee=self.committee, user=self.secretary, role=CommitteeMembership.Role.SECRETARY, start_date=today)
        CommitteeMembership.objects.create(committee=self.committee, user=self.viewer, role=CommitteeMembership.Role.VIEWER, start_date=today)
        starts = timezone.now() + timedelta(days=3)
        self.meeting = Meeting.objects.create(committee=self.committee, title="Réunion Phase 2", starts_at=starts, ends_at=starts + timedelta(hours=2), location="Tunis", agenda="Valider le portefeuille", created_by=self.secretary, status=Meeting.Status.PLANNED)
        self.project = ProjectOpportunity.objects.create(committee=self.committee, title="Projet régional", country="Tunisie", funder="Fonds climat", owner=self.secretary, deadline=today + timedelta(days=20), status=ProjectOpportunity.Status.STUDY)
        self.decision = Decision.objects.create(committee=self.committee, meeting=self.meeting, project=self.project, title="Décision prioritaire", description="Décider du lancement.", decision_date=today, follow_up_owner=self.secretary)
        self.action = ActionItem.objects.create(decision=self.decision, title="Finaliser le dossier", assignee=self.secretary, due_date=today + timedelta(days=10), status=ActionItem.Status.TODO)

    def test_complete_meeting_lifecycle(self):
        self.client.force_login(self.secretary)
        transitions = [
            ("hold", Meeting.Status.HELD),
            ("prepare_minutes", Meeting.Status.MINUTES_DRAFT),
            ("submit_minutes", Meeting.Status.MINUTES_REVIEW),
            ("approve_minutes", Meeting.Status.MINUTES_APPROVED),
            ("close", Meeting.Status.CLOSED),
        ]
        for transition, expected in transitions:
            response = self.client.post(reverse("meeting-transition", args=[self.meeting.pk, transition]))
            self.assertEqual(response.status_code, 302)
            self.meeting.refresh_from_db()
            self.assertEqual(self.meeting.status, expected)
        self.assertEqual(self.meeting.audit_events.count() if hasattr(self.meeting, "audit_events") else 0, 0)

    def test_manager_can_edit_phase_two_objects(self):
        self.client.force_login(self.secretary)
        response = self.client.post(reverse("meeting-update", args=[self.meeting.pk]), {
            "title": "Réunion révisée", "starts_at": self.meeting.starts_at.strftime("%Y-%m-%dT%H:%M"), "ends_at": self.meeting.ends_at.strftime("%Y-%m-%dT%H:%M"), "location": "Salle A", "agenda": "Nouvel ordre", "summary": "Résumé",
        })
        self.assertRedirects(response, reverse("meeting-detail", args=[self.meeting.pk]))
        response = self.client.post(reverse("project-update", args=[self.project.pk]), {
            "title": "Projet régional révisé", "description": "Description", "country": "Tunisie", "funder": "Fonds climat", "estimated_budget": "100000", "currency": "EUR", "deadline": self.project.deadline.isoformat(), "owner": self.secretary.pk, "priority": 1, "progress": 55, "next_action": "Soumettre", "status": ProjectOpportunity.Status.ACTIVE,
        })
        self.assertRedirects(response, reverse("project-detail", args=[self.project.pk]))
        response = self.client.post(reverse("decision-update", args=[self.decision.pk]), {
            "title": "Décision révisée", "description": "Texte", "project": self.project.pk, "decision_date": timezone.localdate(), "follow_up_owner": self.secretary.pk, "expected_result": "Résultat", "priority": 1, "status": Decision.Status.IN_PROGRESS,
        })
        self.assertRedirects(response, reverse("meeting-detail", args=[self.meeting.pk]))
        response = self.client.post(reverse("action-edit", args=[self.action.pk]), {
            "title": "Action révisée", "description": "Texte", "assignee": self.secretary.pk, "start_date": timezone.localdate(), "due_date": self.action.due_date, "priority": 1,
        })
        self.assertRedirects(response, reverse("action-detail", args=[self.action.pk]))
        self.project.refresh_from_db()
        self.action.refresh_from_db()
        self.assertEqual((self.project.progress, self.action.title), (55, "Action révisée"))

    def test_participant_edit_and_remove(self):
        participant = MeetingParticipant.objects.create(meeting=self.meeting, external_name="Invité", meeting_role="Expert")
        self.client.force_login(self.secretary)
        response = self.client.post(reverse("meeting-participant-update", args=[participant.pk]), {"external_name": "Experte invitée", "function": "Finance", "meeting_role": "Expert ad hoc", "is_present": "on"})
        self.assertRedirects(response, reverse("meeting-detail", args=[self.meeting.pk]))
        participant.refresh_from_db()
        self.assertTrue(participant.is_present)
        response = self.client.post(reverse("meeting-participant-delete", args=[participant.pk]))
        self.assertRedirects(response, reverse("meeting-detail", args=[self.meeting.pk]))
        self.assertFalse(MeetingParticipant.objects.filter(pk=participant.pk).exists())

    def test_search_filters_dashboard_and_document_hub(self):
        self.client.force_login(self.secretary)
        upload = SimpleUploadedFile("preuve.pdf", b"%PDF-1.4\n%test", content_type="application/pdf")
        response = self.client.post(reverse("project-document-upload", args=[self.project.pk]), {"title": "Preuve régionale", "description": "Pièce", "category": "preuve", "upload": upload})
        self.assertRedirects(response, reverse("project-detail", args=[self.project.pk]))
        self.assertContains(self.client.get(reverse("global-search"), {"q": "régional"}), "Projet régional")
        self.assertContains(self.client.get(reverse("project-list"), {"country": "Tunisie", "funder": "Fonds climat"}), "Projet régional")
        self.assertContains(self.client.get(reverse("action-list"), {"status": "todo", "due": "soon"}), "Finaliser le dossier")
        self.assertContains(self.client.get(reverse("document-list"), {"category": "preuve", "context": "project"}), "Preuve régionale")
        dashboard = self.client.get(reverse("dashboard"), {"committee": self.committee.pk, "country": "Tunisie"})
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, "Échéances bailleurs")

    def test_csv_excel_pdf_exports_use_current_filters(self):
        self.client.force_login(self.viewer)
        csv_response = self.client.get(reverse("action-export-csv"), {"status": "todo"})
        self.assertContains(csv_response, "Finaliser le dossier")
        xlsx_response = self.client.get(reverse("action-export-xlsx"), {"status": "todo"})
        self.assertTrue(xlsx_response.content.startswith(b"PK"))
        workbook = load_workbook(BytesIO(xlsx_response.content), read_only=True, data_only=True)
        self.assertEqual(workbook["Actions"]["B5"].value, "Finaliser le dossier")
        pdf_response = self.client.get(reverse("action-export-pdf"), {"status": "todo"})
        self.assertTrue(pdf_response.content.startswith(b"%PDF"))

    def test_viewer_cannot_edit_and_outsider_cannot_search_committee_data(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("project-update", args=[self.project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("meeting-transition", args=[self.meeting.pk, "hold"])).status_code, 403)
        self.client.force_login(self.outsider)
        response = self.client.get(reverse("global-search"), {"q": "régional"})
        self.assertNotContains(response, "Projet régional")
