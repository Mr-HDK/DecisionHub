from datetime import date, timedelta
from random import Random

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.governance.models import ActionItem, Committee, CommitteeMembership, Decision, Meeting, MeetingParticipant, MeetingProject, ProjectOpportunity


PASSWORD = "OpenSource-Demo-2026!"


class Command(BaseCommand):
    help = "Crée un jeu de données de démonstration neutre et renouvelable."

    @transaction.atomic
    def handle(self, *args, **options):
        rng = Random()
        User = get_user_model()
        admin, _ = User.objects.update_or_create(
            username="admin@example.org",
            defaults={"email": "admin@example.org", "first_name": "Admin", "last_name": "Demo", "is_staff": True, "is_superuser": True, "is_active": True},
        )
        admin.set_password(PASSWORD)
        admin.save(update_fields=["password"])

        committee, _ = Committee.objects.update_or_create(
            code="demo",
            defaults={"name": "Comité de pilotage", "description": "Espace de démonstration pour une équipe de projet."},
        )
        names = [("Alex", "Martin"), ("Sam", "Diallo"), ("Camille", "Rossi"), ("Noa", "Khan"), ("Maya", "Silva"), ("Lina", "Moreau")]
        users = []
        for first, last in names:
            username = f"{first.lower()}.{last.lower()}"
            user, _ = User.objects.update_or_create(username=username, defaults={"first_name": first, "last_name": last, "is_active": True})
            user.set_password(PASSWORD)
            user.save(update_fields=["password"])
            users.append(user)
            CommitteeMembership.objects.update_or_create(committee=committee, user=user, defaults={"role": CommitteeMembership.Role.MEMBER, "start_date": date.today(), "is_active": True})

        starts = timezone.now() - timedelta(days=rng.randint(2, 18))
        meeting, _ = Meeting.objects.update_or_create(committee=committee, title="Réunion de pilotage — exemple", defaults={"starts_at": starts, "ends_at": starts + timedelta(hours=1), "location": rng.choice(["Salle 1", "Visioconférence", "Bureau projet"]), "agenda": "Priorités, décisions et prochaines étapes.", "summary": "Échanges de démonstration générés automatiquement.", "status": Meeting.Status.MINUTES_APPROVED, "created_by": admin})
        meeting.participants.all().delete()
        MeetingParticipant.objects.bulk_create([MeetingParticipant(meeting=meeting, user=user, meeting_role="Membre", is_present=True) for user in users[:4]])

        projects = []
        for index, (title, country) in enumerate([("Portail de données", "International"), ("Atelier régional", "Europe"), ("Programme terrain", "Afrique")], 1):
            project, _ = ProjectOpportunity.objects.update_or_create(committee=committee, title=title, defaults={"description": "Exemple généré pour illustrer le suivi d’un projet.", "country": country, "funder": "Partenaire exemple", "currency": "EUR", "owner": users[index % len(users)], "priority": index, "progress": rng.randint(15, 80), "next_action": "Préparer le prochain livrable", "status": ProjectOpportunity.Status.ACTIVE})
            projects.append(project)
        meeting.meeting_projects.all().delete()
        MeetingProject.objects.bulk_create([MeetingProject(meeting=meeting, project=project) for project in projects])

        meeting.decisions.all().delete()
        for index, project in enumerate(projects, 1):
            decision = Decision.objects.create(committee=committee, meeting=meeting, project=project, title=f"Décision exemple {index}", description="Décision de démonstration à adapter à votre contexte.", decision_date=starts.date(), follow_up_owner=users[index % len(users)], priority=index, status=Decision.Status.IN_PROGRESS)
            ActionItem.objects.create(decision=decision, title=f"Action exemple {index}", description="Action générée pour montrer le cycle de suivi.", assignee=users[(index + 1) % len(users)], start_date=starts.date(), due_date=starts.date() + timedelta(days=14), priority=index, progress=rng.randint(0, 70), status=ActionItem.Status.IN_PROGRESS)

        self.stdout.write(self.style.SUCCESS(f"Données de démonstration créées. Connexion : admin@example.org / {PASSWORD}"))
