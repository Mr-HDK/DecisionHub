from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class CommitteeQuerySet(models.QuerySet):
    def for_user(self, user):
        if not user.is_authenticated:
            return self.none()
        if user.is_superuser:
            return self
        return self.filter(memberships__user=user, memberships__is_active=True).distinct()


class Committee(TimeStampedModel):
    name = models.CharField("nom", max_length=180)
    code = models.SlugField("code", max_length=30, unique=True)
    description = models.TextField("description", blank=True)
    is_active = models.BooleanField("actif", default=True)
    objects = CommitteeQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        verbose_name = "comité"

    def __str__(self):
        return f"{self.code.upper()} — {self.name}"


class CommitteeMembership(TimeStampedModel):
    class Role(models.TextChoices):
        PLATFORM_ADMIN = "platform_admin", "Administrateur de la plateforme"
        SECRETARY = "secretary", "Secrétaire du comité"
        MEMBER = "member", "Membre du comité"
        VIEWER = "viewer", "Lecteur ou auditeur"

    committee = models.ForeignKey(Committee, related_name="memberships", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="committee_memberships", on_delete=models.CASCADE)
    role = models.CharField("rôle", max_length=30, choices=Role.choices, default=Role.MEMBER)
    start_date = models.DateField("date de début")
    end_date = models.DateField("date de fin", null=True, blank=True)
    is_active = models.BooleanField("actif", default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["committee", "user"], name="unique_committee_membership")]
        ordering = ["committee", "user__last_name"]

    def clean(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "La date de fin doit suivre la date de début."})


class Meeting(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Brouillon"
        PLANNED = "planned", "Planifiée"
        HELD = "held", "Tenue"
        MINUTES_DRAFT = "minutes_draft", "PV en préparation"
        MINUTES_REVIEW = "minutes_review", "PV à valider"
        MINUTES_APPROVED = "minutes_approved", "PV validé"
        CLOSED = "closed", "Clôturée"
        CANCELLED = "cancelled", "Annulée"

    committee = models.ForeignKey(Committee, related_name="meetings", on_delete=models.PROTECT)
    title = models.CharField("titre", max_length=220)
    starts_at = models.DateTimeField("date et heure de début")
    ends_at = models.DateTimeField("date et heure de fin")
    location = models.CharField("lieu ou visioconférence", max_length=255, blank=True)
    agenda = models.TextField("ordre du jour", blank=True)
    summary = models.TextField("résumé", blank=True)
    minutes_conclusion = models.TextField("conclusion du procès-verbal", blank=True)
    status = models.CharField("statut", max_length=30, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="created_meetings", on_delete=models.PROTECT)

    class Meta:
        ordering = ["-starts_at"]
        indexes = [models.Index(fields=["committee", "starts_at"])]

    def clean(self):
        if self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "La fin doit être postérieure au début."})

    def __str__(self):
        return self.title


class MinutesRevision(models.Model):
    meeting = models.ForeignKey(Meeting, related_name="minutes_revisions", on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="minutes_revisions", on_delete=models.PROTECT)
    agenda = models.TextField("objectifs et ordre du jour", blank=True)
    summary = models.TextField("activités et échanges", blank=True)
    conclusion = models.TextField("conclusion", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class MeetingParticipant(TimeStampedModel):
    meeting = models.ForeignKey(Meeting, related_name="participants", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="meeting_participations", null=True, blank=True, on_delete=models.SET_NULL)
    external_name = models.CharField("participant externe", max_length=180, blank=True)
    function = models.CharField("fonction", max_length=180, blank=True)
    is_present = models.BooleanField("présent", default=False)
    meeting_role = models.CharField("rôle pendant la réunion", max_length=120, blank=True)

    def clean(self):
        if not self.user and not self.external_name:
            raise ValidationError("Sélectionnez un utilisateur ou indiquez un participant externe.")


class ProjectOpportunity(TimeStampedModel):
    class Status(models.TextChoices):
        IDENTIFIED = "identified", "Identifiée"
        STUDY = "study", "À l’étude"
        ACTIVE = "active", "Active"
        WON = "won", "Obtenue"
        LOST = "lost", "Non retenue"
        ARCHIVED = "archived", "Archivée"

    committee = models.ForeignKey(Committee, related_name="projects", on_delete=models.PROTECT)
    title = models.CharField("intitulé", max_length=240)
    description = models.TextField("description", blank=True)
    country = models.CharField("pays", max_length=100, blank=True)
    funder = models.CharField("bailleur ou mécanisme", max_length=180, blank=True)
    estimated_budget = models.DecimalField("budget estimatif", max_digits=16, decimal_places=2, null=True, blank=True)
    currency = models.CharField("devise", max_length=3, default="EUR")
    deadline = models.DateField("date limite", null=True, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="owned_projects", null=True, blank=True, on_delete=models.SET_NULL)
    priority = models.PositiveSmallIntegerField("priorité", default=2, validators=[MinValueValidator(1), MaxValueValidator(3)])
    progress = models.PositiveSmallIntegerField("avancement", default=0, validators=[MaxValueValidator(100)])
    next_action = models.CharField("prochaine action", max_length=255, blank=True)
    status = models.CharField("statut", max_length=20, choices=Status.choices, default=Status.IDENTIFIED)


class MeetingProject(models.Model):
    meeting = models.ForeignKey(Meeting, related_name="meeting_projects", on_delete=models.CASCADE)
    project = models.ForeignKey(ProjectOpportunity, related_name="project_meetings", on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["meeting", "project"], name="unique_meeting_project")]


class Decision(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Ouverte"
        IN_PROGRESS = "in_progress", "En suivi"
        CLOSED = "closed", "Clôturée"
        CANCELLED = "cancelled", "Annulée"

    committee = models.ForeignKey(Committee, related_name="decisions", on_delete=models.PROTECT)
    meeting = models.ForeignKey(Meeting, related_name="decisions", on_delete=models.PROTECT)
    project = models.ForeignKey(ProjectOpportunity, related_name="decisions", null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField("titre", max_length=240)
    description = models.TextField("description")
    decision_date = models.DateField("date de décision")
    follow_up_owner = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="followed_decisions", null=True, blank=True, on_delete=models.SET_NULL)
    expected_result = models.TextField("résultat attendu", blank=True)
    priority = models.PositiveSmallIntegerField("priorité", default=2, validators=[MinValueValidator(1), MaxValueValidator(3)])
    status = models.CharField("statut", max_length=20, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ["-decision_date"]
        indexes = [models.Index(fields=["committee", "status"])]


class ActionItem(TimeStampedModel):
    class Status(models.TextChoices):
        TODO = "todo", "À faire"
        IN_PROGRESS = "in_progress", "En cours"
        BLOCKED = "blocked", "Bloquée"
        DONE = "done", "Réalisée"
        CANCELLED = "cancelled", "Annulée"

    decision = models.ForeignKey(Decision, related_name="actions", on_delete=models.PROTECT)
    title = models.CharField("titre", max_length=240)
    description = models.TextField("description", blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="assigned_actions", on_delete=models.PROTECT)
    contributors = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="contributed_actions", blank=True)
    start_date = models.DateField("date de début", null=True, blank=True)
    due_date = models.DateField("échéance", null=True, blank=True)
    priority = models.PositiveSmallIntegerField("priorité", default=2, validators=[MinValueValidator(1), MaxValueValidator(3)])
    progress = models.PositiveSmallIntegerField("avancement", default=0, validators=[MaxValueValidator(100)])
    status = models.CharField("statut", max_length=20, choices=Status.choices, default=Status.TODO)
    blocking_reason = models.TextField("cause de blocage", blank=True)
    completed_at = models.DateTimeField("date de réalisation", null=True, blank=True)
    last_progress_at = models.DateTimeField("dernière mise à jour", null=True, blank=True)

    class Meta:
        ordering = ["due_date", "-priority"]
        indexes = [models.Index(fields=["status", "due_date"])]

    def clean(self):
        if self.status == self.Status.BLOCKED and not self.blocking_reason:
            raise ValidationError({"blocking_reason": "Précisez la cause du blocage."})
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValidationError({"due_date": "L’échéance doit suivre la date de début."})


class ProgressUpdate(models.Model):
    action = models.ForeignKey(ActionItem, related_name="progress_updates", on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="progress_updates", on_delete=models.PROTECT)
    comment = models.TextField("commentaire", blank=True)
    old_status = models.CharField(max_length=20, choices=ActionItem.Status.choices, blank=True)
    new_status = models.CharField(max_length=20, choices=ActionItem.Status.choices, blank=True)
    old_progress = models.PositiveSmallIntegerField(null=True, blank=True)
    new_progress = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class DocumentReference(models.Model):
    class Provider(models.TextChoices):
        LOCAL = "local", "Stockage local"
        PAPERLESS = "paperless", "Paperless-ngx"

    class SyncStatus(models.TextChoices):
        AVAILABLE = "available", "Disponible"
        PENDING = "pending", "En attente"
        PROCESSING = "processing", "Traitement documentaire"
        ERROR = "error", "Erreur de synchronisation"

    committee = models.ForeignKey(Committee, related_name="documents", on_delete=models.PROTECT)
    meeting = models.ForeignKey(Meeting, related_name="documents", null=True, blank=True, on_delete=models.SET_NULL)
    project = models.ForeignKey(ProjectOpportunity, related_name="documents", null=True, blank=True, on_delete=models.SET_NULL)
    decision = models.ForeignKey(Decision, related_name="documents", null=True, blank=True, on_delete=models.SET_NULL)
    action = models.ForeignKey(ActionItem, related_name="documents", null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField("titre", max_length=240)
    description = models.TextField("description", blank=True)
    category = models.CharField("catégorie", max_length=80)
    provider = models.CharField("fournisseur", max_length=20, choices=Provider.choices, default=Provider.LOCAL)
    external_id = models.CharField("identifiant externe", max_length=120, blank=True)
    local_file = models.FileField("fichier local", upload_to="documents/%Y/%m/", blank=True)
    original_name = models.CharField("nom original", max_length=255, blank=True)
    mime_type = models.CharField("type MIME", max_length=120, blank=True)
    size = models.PositiveBigIntegerField("taille", default=0)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="uploaded_documents", on_delete=models.PROTECT)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    sync_status = models.CharField("synchronisation", max_length=20, choices=SyncStatus.choices, default=SyncStatus.AVAILABLE)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(local_file__isnull=False) | ~Q(external_id=""), name="document_has_storage_reference"
        )]


class AuditEvent(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="audit_events", null=True, on_delete=models.SET_NULL)
    event_type = models.CharField("type d’événement", max_length=80)
    object_type = models.CharField("objet concerné", max_length=100)
    object_id = models.CharField("identifiant de l’objet", max_length=80)
    old_value = models.JSONField("ancienne valeur", null=True, blank=True)
    new_value = models.JSONField("nouvelle valeur", null=True, blank=True)
    ip_address = models.GenericIPAddressField("adresse IP", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField("informations complémentaires", default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["object_type", "object_id"])]


class Notification(models.Model):
    class Kind(models.TextChoices):
        DEADLINE = "deadline", "Échéance"
        MEETING = "meeting", "Réunion"
        MINUTES = "minutes", "Procès-verbal"
        SYSTEM = "system", "Système"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="notifications", on_delete=models.CASCADE)
    kind = models.CharField("type", max_length=20, choices=Kind.choices, default=Kind.SYSTEM)
    title = models.CharField("titre", max_length=180)
    message = models.TextField("message")
    target_url = models.CharField("lien", max_length=255, blank=True)
    read_at = models.DateTimeField("lu le", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "read_at", "created_at"])]

    @property
    def is_read(self):
        return self.read_at is not None
