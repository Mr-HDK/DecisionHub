from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.governance.models import ActionItem, Meeting, Notification


class Command(BaseCommand):
    help = "Génère les rappels internes pour les échéances, réunions et PV."

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        horizon = today + timedelta(days=7)
        created = 0

        actions = ActionItem.objects.select_related("assignee").filter(
            due_date__isnull=False,
            due_date__lte=horizon,
        ).exclude(status__in=[ActionItem.Status.DONE, ActionItem.Status.CANCELLED])
        for action in actions:
            overdue = action.due_date < today
            title = "Action en retard" if overdue else "Échéance proche"
            message = f"{action.title} — échéance le {action.due_date:%d/%m/%Y}."
            _, was_created = Notification.objects.get_or_create(
                recipient=action.assignee,
                kind=Notification.Kind.DEADLINE,
                title=title,
                message=message,
                target_url=reverse("action-detail", kwargs={"pk": action.pk}),
            )
            created += int(was_created)

        meetings = Meeting.objects.select_related("created_by").filter(
            starts_at__date__gte=today,
            starts_at__date__lte=horizon,
        ).exclude(status=Meeting.Status.CANCELLED)
        for meeting in meetings:
            participants = meeting.participants.filter(user__isnull=False).values_list("user", flat=True)
            for user_id in participants:
                _, was_created = Notification.objects.get_or_create(
                    recipient_id=user_id,
                    kind=Notification.Kind.MEETING,
                    title="Réunion à venir",
                    message=f"{meeting.title} — {meeting.starts_at:%d/%m/%Y à %H:%M}.",
                    target_url=reverse("meeting-detail", kwargs={"pk": meeting.pk}),
                )
                created += int(was_created)

        review_meetings = Meeting.objects.filter(status=Meeting.Status.MINUTES_REVIEW).select_related("created_by")
        for meeting in review_meetings:
            _, was_created = Notification.objects.get_or_create(
                recipient=meeting.created_by,
                kind=Notification.Kind.MINUTES,
                title="PV à valider",
                message=f"Le procès-verbal « {meeting.title} » attend votre validation.",
                target_url=reverse("meeting-minutes-preview", kwargs={"pk": meeting.pk}),
            )
            created += int(was_created)

        self.stdout.write(self.style.SUCCESS(f"{created} notification(s) créée(s)."))
