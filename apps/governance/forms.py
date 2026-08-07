from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from pathlib import Path
from django.utils import timezone

from .models import (
    ActionItem, Committee, CommitteeMembership, Decision, DocumentReference,
    Meeting, MeetingParticipant, ProgressUpdate, ProjectOpportunity,
)


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "form-control")
            if name in self.errors:
                field.widget.attrs["aria-invalid"] = "true"
                field.widget.attrs["aria-describedby"] = f"id_{name}-error"


class CommitteeForm(StyledModelForm):
    class Meta:
        model = Committee
        fields = ["name", "code", "description", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}


class MembershipForm(StyledModelForm):
    start_date = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}))

    class Meta:
        model = CommitteeMembership
        fields = ["user", "role", "start_date", "end_date", "is_active"]
        widgets = {"end_date": forms.DateInput(attrs={"type": "date"})}


class MeetingForm(StyledModelForm):
    class Meta:
        model = Meeting
        fields = ["committee", "title", "starts_at", "ends_at", "location", "agenda", "summary", "status"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Réunion de pilotage — exemple"}),
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "location": forms.TextInput(attrs={"placeholder": "En présentiel"}),
            "agenda": forms.Textarea(attrs={"rows": 6, "placeholder": "Examiner les opportunités actuelles de mobilisation de ressources…"}),
            "summary": forms.Textarea(attrs={"rows": 5, "placeholder": "Le comité a examiné l’initiative programme partenaire avec partenaire technique…"}),
        }

    def __init__(self, *args, **kwargs):
        committees = kwargs.pop("committees", None)
        super().__init__(*args, **kwargs)
        if committees is not None:
            self.fields["committee"].queryset = committees
        if not self.instance.pk:
            self.fields["status"].choices = [
                (Meeting.Status.DRAFT, Meeting.Status.DRAFT.label),
                (Meeting.Status.PLANNED, Meeting.Status.PLANNED.label),
            ]
        self.fields["starts_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["ends_at"].input_formats = ["%Y-%m-%dT%H:%M"]


class MeetingUpdateForm(MeetingForm):
    class Meta(MeetingForm.Meta):
        fields = ["title", "starts_at", "ends_at", "location", "agenda", "summary"]


class MinutesContentForm(StyledModelForm):
    class Meta:
        model = Meeting
        fields = ["agenda", "summary", "minutes_conclusion"]
        labels = {
            "agenda": "Objectifs et ordre du jour",
            "summary": "Activités et échanges",
            "minutes_conclusion": "Conclusion",
        }
        widgets = {
            "agenda": forms.Textarea(attrs={"rows": 7}),
            "summary": forms.Textarea(attrs={"rows": 14}),
            "minutes_conclusion": forms.Textarea(attrs={"rows": 6, "placeholder": "Synthèse finale, réserves ou points à reprendre lors de la prochaine réunion…"}),
        }


class PVImportUploadForm(forms.Form):
    committee = forms.ModelChoiceField(label="Comité", queryset=Committee.objects.none())
    upload = forms.FileField(
        label="Procès-verbal Word ou PDF",
        help_text="DOCX ou PDF, 10 Mo maximum. Rien ne sera créé avant votre confirmation.",
        widget=forms.ClearableFileInput(attrs={"accept": ".docx,.pdf"}),
    )

    def __init__(self, *args, committees, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["committee"].queryset = committees
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean_upload(self):
        upload = self.cleaned_data["upload"]
        extension = Path(upload.name).suffix.lower()
        if extension not in {".docx", ".pdf"}:
            raise forms.ValidationError("Sélectionnez un fichier DOCX ou PDF.")
        if upload.size > settings.APP_MAX_UPLOAD_SIZE:
            raise forms.ValidationError("Le fichier dépasse la taille maximale autorisée.")
        return upload


class PVImportMeetingReviewForm(forms.Form):
    title = forms.CharField(label="Titre de la réunion", max_length=220)
    starts_at = forms.DateTimeField(label="Début", input_formats=["%Y-%m-%dT%H:%M"], widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    ends_at = forms.DateTimeField(label="Fin", input_formats=["%Y-%m-%dT%H:%M"], widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    location = forms.CharField(label="Lieu", max_length=255, required=False)
    agenda = forms.CharField(label="Objectifs et ordre du jour", required=False, widget=forms.Textarea(attrs={"rows": 7}))
    summary = forms.CharField(label="Activités et échanges", required=False, widget=forms.Textarea(attrs={"rows": 12}))
    conclusion = forms.CharField(label="Conclusion", required=False, widget=forms.Textarea(attrs={"rows": 5}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("starts_at") and cleaned.get("ends_at") and cleaned["ends_at"] <= cleaned["starts_at"]:
            self.add_error("ends_at", "La fin doit être postérieure au début.")
        return cleaned


class PVImportActionForm(forms.Form):
    selected = forms.BooleanField(label="Créer", required=False, initial=True)
    title = forms.CharField(label="Action", max_length=240)
    decision_title = forms.CharField(label="Décision associée", max_length=240)
    assignee = forms.ModelChoiceField(label="Responsable", queryset=get_user_model().objects.none(), required=False)
    contributors = forms.ModelMultipleChoiceField(label="Contributeurs", queryset=get_user_model().objects.none(), required=False)
    due_date = forms.DateField(label="Échéance", required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *args, committee, **kwargs):
        super().__init__(*args, **kwargs)
        users = get_user_model().objects.filter(
            committee_memberships__committee=committee,
            committee_memberships__is_active=True,
        ).distinct().order_by("last_name", "first_name")
        self.fields["assignee"].queryset = users
        self.fields["contributors"].queryset = users
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("selected") and not cleaned.get("assignee"):
            self.add_error("assignee", "Sélectionnez un responsable ou décochez cette action.")
        return cleaned


class ProjectForm(StyledModelForm):
    class Meta:
        model = ProjectOpportunity
        fields = ["committee", "title", "description", "country", "funder", "estimated_budget", "currency", "deadline", "owner", "priority", "progress", "next_action", "status"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Initiative programme partenaire – Partenariat potentiel avec partenaire technique"}),
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "Décrivez le contexte et le résultat attendu…"}),
            "country": forms.TextInput(attrs={"placeholder": "pays prioritaire"}),
            "funder": forms.TextInput(attrs={"placeholder": "programme partenaire"}),
            "estimated_budget": forms.NumberInput(attrs={"placeholder": "10000000"}),
            "deadline": forms.DateInput(attrs={"type": "date"}),
            "next_action": forms.TextInput(attrs={"placeholder": "Coordonner le montage de la proposition programme partenaire"}),
        }

    def __init__(self, *args, committee=None, committees=None, **kwargs):
        super().__init__(*args, **kwargs)
        if committees is not None:
            self.fields["committee"].queryset = committees
            if committee is None:
                self.fields["owner"].queryset = get_user_model().objects.filter(
                    committee_memberships__committee__in=committees,
                    committee_memberships__is_active=True,
                ).distinct()
        if committee:
            self.fields["owner"].queryset = get_user_model().objects.filter(committee_memberships__committee=committee, committee_memberships__is_active=True).distinct()


class ProjectUpdateForm(ProjectForm):
    class Meta(ProjectForm.Meta):
        fields = ["title", "description", "country", "funder", "estimated_budget", "currency", "deadline", "owner", "priority", "progress", "next_action", "status"]


class DecisionForm(StyledModelForm):
    class Meta:
        model = Decision
        fields = ["title", "description", "project", "decision_date", "follow_up_owner", "expected_result", "priority", "status"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Concentrer en priorité les efforts programme partenaire sur le pays prioritaire"}),
            "description": forms.Textarea(attrs={"rows": 5, "placeholder": "Un engagement formel du pays prioritaire est requis avant le montage complet…"}),
            "expected_result": forms.Textarea(attrs={"rows": 3, "placeholder": "Engagement officiel du pays prioritaire obtenu"}),
            "decision_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, committee=None, **kwargs):
        super().__init__(*args, **kwargs)
        if committee:
            self.fields["project"].queryset = committee.projects.all()
            self.fields["follow_up_owner"].queryset = get_user_model().objects.filter(committee_memberships__committee=committee, committee_memberships__is_active=True).distinct()


class ActionItemForm(StyledModelForm):
    class Meta:
        model = ActionItem
        fields = ["title", "description", "assignee", "contributors", "start_date", "due_date", "priority", "progress", "status", "blocking_reason"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Actualiser la cartographie des projets et initiatives en cours"}),
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "Précisions opérationnelles issues du suivi de la décision"}),
            "blocking_reason": forms.Textarea(attrs={"rows": 3, "placeholder": "Ex. engagement officiel du pays ciblé non reçu"}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "contributors": forms.SelectMultiple(attrs={"size": 5}),
        }

    def __init__(self, *args, committee=None, **kwargs):
        super().__init__(*args, **kwargs)
        if committee:
            users = get_user_model().objects.filter(committee_memberships__committee=committee, committee_memberships__is_active=True).distinct()
            self.fields["assignee"].queryset = users
            self.fields["contributors"].queryset = users


class ActionMetadataForm(ActionItemForm):
    class Meta(ActionItemForm.Meta):
        fields = ["title", "description", "assignee", "contributors", "start_date", "due_date", "priority"]


class ProgressUpdateForm(StyledModelForm):
    comment = forms.CharField(
        label="Commentaire (facultatif)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "La lettre officielle des autorités nationales a été reçue."}),
    )
    blocking_reason = forms.CharField(label="Cause du blocage", required=False, widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Ex. lettre officielle du pays ciblé en attente"}))

    class Meta:
        model = ProgressUpdate
        fields = ["comment", "new_status", "new_progress"]
        labels = {"new_status": "Nouveau statut", "new_progress": "Nouvel avancement (%)"}
        widgets = {"new_progress": forms.NumberInput(attrs={"min": 0, "max": 100})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_progress"].required = True
        self.fields["new_progress"].help_text = "Indiquez l’avancement réel entre 0 et 100 %. Une action réalisée est enregistrée à 100 %."
        self.fields["new_status"].help_text = "Choisissez « Bloquée » pour exiger une cause, ou « Réalisée » pour clôturer l’action."
        self.fields["comment"].help_text = "Ajoutez un contexte si nécessaire ; la mise à jour peut être enregistrée sans commentaire."
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("new_status") == ActionItem.Status.BLOCKED and not cleaned.get("blocking_reason"):
            self.add_error("blocking_reason", "Précisez la cause du blocage.")
        if cleaned.get("new_status") == ActionItem.Status.DONE:
            cleaned["new_progress"] = 100
        elif cleaned.get("new_progress") == 100:
            self.add_error("new_status", "Choisissez le statut « Réalisée » pour enregistrer 100 %.")
        return cleaned


class DocumentUploadForm(StyledModelForm):
    upload = forms.FileField(label="Fichier")

    class Meta:
        model = DocumentReference
        fields = ["title", "description", "category"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Procès-verbal — exemple"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "Décrivez brièvement le document"}),
            "category": forms.TextInput(attrs={"placeholder": "Procès-verbal"}),
        }

    def clean_upload(self):
        upload = self.cleaned_data["upload"]
        extension = Path(upload.name).suffix.lower()
        if extension not in settings.APP_ALLOWED_EXTENSIONS:
            raise forms.ValidationError("Ce type de fichier n’est pas autorisé.")
        if upload.content_type not in settings.APP_ALLOWED_MIME_TYPES:
            raise forms.ValidationError("Le type MIME du fichier n’est pas autorisé.")
        if upload.size > settings.APP_MAX_UPLOAD_SIZE:
            raise forms.ValidationError("Le fichier dépasse la taille maximale autorisée.")
        return upload


class MeetingProjectsForm(forms.Form):
    projects = forms.ModelMultipleChoiceField(
        label="Projets et opportunités",
        queryset=ProjectOpportunity.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, meeting, **kwargs):
        super().__init__(*args, **kwargs)
        self.meeting = meeting
        self.fields["projects"].queryset = meeting.committee.projects.all()
        self.fields["projects"].initial = meeting.meeting_projects.values_list("project_id", flat=True)


class MeetingParticipantForm(StyledModelForm):
    class Meta:
        model = MeetingParticipant
        fields = ["user", "external_name", "function", "meeting_role", "is_present"]
        help_texts = {
            "user": "Sélectionnez un membre interne ou renseignez un participant externe.",
            "meeting_role": "Rôles du PV : Président, membre, expert technique, communication, rapporteur.",
        }
        widgets = {
            "external_name": forms.TextInput(attrs={"placeholder": "Nom tel qu’il figure dans le PV"}),
            "function": forms.TextInput(attrs={"placeholder": "Fonction uniquement si elle est documentée"}),
            "meeting_role": forms.TextInput(attrs={"placeholder": "Membre du comité"}),
        }

    def __init__(self, *args, committee, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = get_user_model().objects.filter(
            committee_memberships__committee=committee,
            committee_memberships__is_active=True,
        ).distinct()


ACCOUNT_ROLE_CHOICES = [
    (CommitteeMembership.Role.SECRETARY, CommitteeMembership.Role.SECRETARY.label),
    (CommitteeMembership.Role.MEMBER, CommitteeMembership.Role.MEMBER.label),
    (CommitteeMembership.Role.VIEWER, CommitteeMembership.Role.VIEWER.label),
]


class AccountCreateForm(forms.Form):
    username = forms.CharField(
        label="Nom d’utilisateur",
        max_length=150,
        help_text="Une adresse professionnelle peut servir d’identifiant, par exemple prenom.nom@example.org.",
        widget=forms.TextInput(attrs={"placeholder": "prenom.nom ou prenom.nom@example.org", "autocomplete": "username"}),
    )
    email = forms.EmailField(
        label="Adresse e-mail",
        required=False,
        widget=forms.EmailInput(attrs={"placeholder": "prenom.nom@example.org", "autocomplete": "email"}),
    )
    first_name = forms.CharField(label="Prénom", max_length=150)
    last_name = forms.CharField(label="Nom", max_length=150)
    committee = forms.ModelChoiceField(label="Comité", queryset=Committee.objects.filter(is_active=True))
    role = forms.ChoiceField(
        label="Rôle dans le comité",
        choices=ACCOUNT_ROLE_CHOICES,
        initial=CommitteeMembership.Role.MEMBER,
    )
    password1 = forms.CharField(
        label="Mot de passe initial",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirmer le mot de passe",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    is_active = forms.BooleanField(label="Compte actif", required=False, initial=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Ce nom d’utilisateur existe déjà.")
        return username

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password1")
        if password and password != cleaned.get("password2"):
            self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
        if password:
            candidate = get_user_model()(
                username=cleaned.get("username", ""),
                first_name=cleaned.get("first_name", ""),
                last_name=cleaned.get("last_name", ""),
                email=cleaned.get("email", ""),
            )
            try:
                validate_password(password, user=candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned

    def save(self):
        User = get_user_model()
        user = User.objects.create_user(
            username=self.cleaned_data["username"],
            email=self.cleaned_data.get("email", ""),
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            password=self.cleaned_data["password1"],
            is_active=self.cleaned_data.get("is_active", False),
        )
        CommitteeMembership.objects.create(
            committee=self.cleaned_data["committee"],
            user=user,
            role=self.cleaned_data["role"],
            start_date=timezone.localdate(),
            is_active=True,
        )
        return user


class AccountUpdateForm(AccountCreateForm):
    password1 = forms.CharField(
        label="Nouveau mot de passe",
        required=False,
        strip=False,
        help_text="Laissez vide pour conserver le mot de passe actuel.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirmer le nouveau mot de passe",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, instance, **kwargs):
        self.instance = instance
        membership = instance.committee_memberships.filter(is_active=True).select_related("committee").first()
        initial = kwargs.setdefault("initial", {})
        initial.update({
            "username": instance.username,
            "email": instance.email,
            "first_name": instance.first_name,
            "last_name": instance.last_name,
            "committee": membership.committee_id if membership else None,
            "role": membership.role if membership else CommitteeMembership.Role.MEMBER,
            "is_active": instance.is_active,
        })
        super().__init__(*args, **kwargs)
        if instance.is_superuser:
            self.fields["committee"].required = False
            self.fields["role"].required = False

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if get_user_model().objects.filter(username__iexact=username).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce nom d’utilisateur existe déjà.")
        return username

    def save(self):
        user = self.instance
        user.username = self.cleaned_data["username"]
        user.email = self.cleaned_data.get("email", "")
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.is_active = self.cleaned_data.get("is_active", False)
        if self.cleaned_data.get("password1"):
            user.set_password(self.cleaned_data["password1"])
        user.save()
        if self.cleaned_data.get("committee"):
            CommitteeMembership.objects.update_or_create(
                committee=self.cleaned_data["committee"],
                user=user,
                defaults={
                    "role": self.cleaned_data["role"],
                    "start_date": timezone.localdate(),
                    "end_date": None,
                    "is_active": True,
                },
            )
        return user
