from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.governance.models import (
    ActionItem,
    Committee,
    CommitteeMembership,
    Decision,
    Meeting,
    MeetingParticipant,
)


class MeetingMinutesTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.secretary = User.objects.create_user(
            "secretary-pv", first_name="Samira", last_name="Test", password="test-password"
        )
        self.viewer = User.objects.create_user("viewer-pv", password="test-password")
        self.outsider = User.objects.create_user("outsider-pv", password="test-password")
        self.committee = Committee.objects.create(name="Comité de test", code="ctest")
        today = timezone.localdate()
        CommitteeMembership.objects.create(
            committee=self.committee,
            user=self.secretary,
            role=CommitteeMembership.Role.SECRETARY,
            start_date=today,
        )
        CommitteeMembership.objects.create(
            committee=self.committee,
            user=self.viewer,
            role=CommitteeMembership.Role.VIEWER,
            start_date=today,
        )
        start = timezone.now() + timedelta(days=2)
        self.meeting = Meeting.objects.create(
            committee=self.committee,
            title="Réunion de production du PV",
            starts_at=start,
            ends_at=start + timedelta(hours=2),
            location="Salle du Conseil",
            agenda="1. Examiner le portefeuille\n2. Valider les prochaines actions",
            summary="Le comité a examiné les priorités du trimestre.",
            created_by=self.secretary,
        )
        self.decision = Decision.objects.create(
            committee=self.committee,
            meeting=self.meeting,
            title="Valider la note conceptuelle",
            description="La note est validée sous réserve des dernières corrections.",
            decision_date=today,
            follow_up_owner=self.secretary,
        )
        ActionItem.objects.create(
            decision=self.decision,
            title="Intégrer les corrections",
            assignee=self.secretary,
            due_date=today + timedelta(days=7),
        )

    def test_secretary_can_add_internal_and_external_participants(self):
        self.client.force_login(self.secretary)
        response = self.client.post(
            reverse("meeting-participant-create", args=[self.meeting.pk]),
            {
                "external_name": "Expert invité",
                "function": "Spécialiste financement",
                "meeting_role": "Experts ad hoc",
                "is_present": "on",
            },
        )
        self.assertRedirects(response, reverse("meeting-detail", args=[self.meeting.pk]))
        participant = MeetingParticipant.objects.get(meeting=self.meeting)
        self.assertEqual(participant.external_name, "Expert invité")
        self.assertTrue(participant.is_present)

    def test_preview_and_exports_share_meeting_content(self):
        MeetingParticipant.objects.create(
            meeting=self.meeting,
            user=self.secretary,
            meeting_role="Présidence",
            is_present=True,
        )
        self.client.force_login(self.viewer)
        preview = self.client.get(reverse("meeting-minutes-preview", args=[self.meeting.pk]))
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "Procès-verbal")
        self.assertContains(preview, "Valider la note conceptuelle")
        self.assertContains(preview, "Intégrer les corrections")

        docx = self.client.get(reverse("meeting-minutes-download", args=[self.meeting.pk, "docx"]))
        self.assertEqual(docx.status_code, 200)
        self.assertEqual(docx.content[:2], b"PK")
        self.assertIn("wordprocessingml.document", docx["Content-Type"])

        pdf = self.client.get(reverse("meeting-minutes-download", args=[self.meeting.pk, "pdf"]))
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertEqual(pdf["Content-Type"], "application/pdf")

    def test_secretary_can_submit_minutes_for_review(self):
        self.meeting.status = Meeting.Status.HELD
        self.meeting.save(update_fields=["status"])
        self.client.force_login(self.secretary)
        response = self.client.post(reverse("meeting-minutes-submit", args=[self.meeting.pk]))
        self.assertRedirects(response, reverse("meeting-minutes-preview", args=[self.meeting.pk]))
        self.meeting.refresh_from_db()
        self.assertEqual(self.meeting.status, Meeting.Status.MINUTES_REVIEW)

    def test_viewer_cannot_mutate_minutes_and_outsider_cannot_read_them(self):
        self.client.force_login(self.viewer)
        self.assertEqual(
            self.client.get(reverse("meeting-participant-create", args=[self.meeting.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("meeting-minutes-submit", args=[self.meeting.pk])).status_code,
            403,
        )
        self.client.force_login(self.outsider)
        self.assertEqual(
            self.client.get(reverse("meeting-minutes-preview", args=[self.meeting.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("meeting-minutes-download", args=[self.meeting.pk, "pdf"])).status_code,
            403,
        )
