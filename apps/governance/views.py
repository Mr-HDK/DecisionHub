import csv
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.forms import formset_factory
from django.db.models.deletion import ProtectedError
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import (
    AccountCreateForm, AccountUpdateForm, ActionItemForm, ActionMetadataForm,
    CommitteeForm, DecisionForm, DocumentUploadForm,
    MeetingForm, MeetingParticipantForm, MeetingProjectsForm, MeetingUpdateForm, MinutesContentForm,
    MembershipForm, ProgressUpdateForm, ProjectForm, ProjectUpdateForm,
    PVImportActionForm, PVImportMeetingReviewForm, PVImportUploadForm,
)
from .models import ActionItem, AuditEvent, Committee, Decision, DocumentReference, Meeting, MeetingParticipant, MeetingProject, MinutesRevision, Notification, ProjectOpportunity
from .permissions import MANAGER_ROLES, require_committee_access
from .storage import LocalDocumentProvider
from .services.minutes import generate_minutes_docx, generate_minutes_pdf, minutes_data
from .services.minutes_import import extract_minutes
from .services.reports import generate_actions_pdf, generate_actions_xlsx


def client_ip(request):
    return request.META.get("REMOTE_ADDR")


def manageable_committees(user):
    if user.is_superuser:
        return Committee.objects.filter(is_active=True)
    return Committee.objects.filter(
        memberships__user=user, memberships__is_active=True, memberships__role__in=MANAGER_ROLES,
    ).distinct()


def audit(request, event_type, obj, new_value=None, old_value=None):
    AuditEvent.objects.create(
        user=request.user, event_type=event_type, object_type=obj.__class__.__name__, object_id=obj.pk,
        old_value=old_value, new_value=new_value, ip_address=client_ip(request),
    )


def can_manage(user, committee):
    return user.is_superuser or committee.memberships.filter(
        user=user, is_active=True, role__in=MANAGER_ROLES,
    ).exists()


def require_platform_admin(user):
    if not user.is_superuser:
        raise PermissionDenied("Seul l’administrateur de la plateforme peut gérer les comptes.")


def filtered_actions(request):
    actions = ActionItem.objects.filter(
        decision__committee__in=Committee.objects.for_user(request.user),
    ).select_related("decision", "decision__committee", "decision__project", "assignee")
    filters = {
        "q": request.GET.get("q", "").strip(),
        "status": request.GET.get("status", ""),
        "committee": request.GET.get("committee", ""),
        "owner": request.GET.get("owner", ""),
        "project": request.GET.get("project", ""),
        "due": request.GET.get("due", ""),
    }
    if filters["q"]:
        actions = actions.filter(Q(title__icontains=filters["q"]) | Q(decision__title__icontains=filters["q"]) | Q(description__icontains=filters["q"]))
    if filters["status"]:
        actions = actions.filter(status=filters["status"])
    if filters["committee"]:
        actions = actions.filter(decision__committee_id=filters["committee"])
    if filters["owner"]:
        actions = actions.filter(assignee_id=filters["owner"])
    if filters["project"]:
        actions = actions.filter(decision__project_id=filters["project"])
    today = timezone.localdate()
    if filters["due"] == "late":
        actions = actions.filter(due_date__lt=today).exclude(status__in=[ActionItem.Status.DONE, ActionItem.Status.CANCELLED])
    elif filters["due"] == "soon":
        actions = actions.filter(due_date__range=(today, today + timedelta(days=14))).exclude(status__in=[ActionItem.Status.DONE, ActionItem.Status.CANCELLED])
    return actions, filters


@login_required
def committee_list(request):
    return render(request, "governance/committee_list.html", {"committees": Committee.objects.for_user(request.user)})


@login_required
def notification_list(request):
    notifications = Notification.objects.filter(recipient=request.user)
    unread = notifications.filter(read_at__isnull=True)
    if request.method == "POST":
        unread.update(read_at=timezone.now())
        messages.success(request, "Toutes les notifications ont été marquées comme lues.")
        return redirect("notification-list")
    return render(request, "governance/notification_list.html", {"notifications": notifications[:50]})


@login_required
def committee_detail(request, code):
    committee = get_object_or_404(Committee, code=code)
    require_committee_access(request.user, committee)
    can_manage_committee = request.user.is_superuser or committee.memberships.filter(
        user=request.user, is_active=True, role__in=MANAGER_ROLES
    ).exists()
    return render(request, "governance/committee_detail.html", {
        "committee": committee,
        "can_manage_committee": can_manage_committee,
        "memberships": committee.memberships.select_related("user"),
        "meetings": committee.meetings.all()[:5],
    })


@login_required
def committee_create(request):
    if not request.user.is_superuser:
        raise PermissionDenied("Seul un administrateur de la plateforme peut créer un comité.")
    form = CommitteeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            committee = form.save()
            AuditEvent.objects.create(user=request.user, event_type="committee.created", object_type="Committee", object_id=committee.pk, new_value={"code": committee.code}, ip_address=client_ip(request))
        messages.success(request, "Le comité a été créé avec succès.")
        return redirect("committee-detail", code=committee.code)
    return render(request, "governance/form.html", {"form": form, "title": "Créer un comité", "submit_label": "Créer le comité"})


@login_required
def membership_create(request, code):
    committee = get_object_or_404(Committee, code=code)
    require_committee_access(request.user, committee, manage=True)
    form = MembershipForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        membership = form.save(commit=False)
        membership.committee = committee
        membership.save()
        AuditEvent.objects.create(user=request.user, event_type="membership.created", object_type="CommitteeMembership", object_id=membership.pk, new_value={"role": membership.role, "user": membership.user_id}, ip_address=client_ip(request))
        messages.success(request, "Le membre a été ajouté au comité.")
        return redirect("committee-detail", code=committee.code)
    return render(request, "governance/form.html", {"form": form, "title": f"Ajouter un membre à {committee.code.upper()}", "submit_label": "Ajouter le membre", "committee": committee})


@login_required
def account_list(request):
    require_platform_admin(request.user)
    accounts = get_user_model().objects.prefetch_related("committee_memberships__committee").order_by(
        "-is_superuser", "last_name", "first_name", "username"
    )
    return render(request, "governance/account_list.html", {"accounts": accounts})


@login_required
def account_create(request):
    require_platform_admin(request.user)
    form = AccountCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            account = form.save()
            audit(request, "account.created", account, {
                "username": account.username,
                "email": account.email,
                "active": account.is_active,
                "committee": form.cleaned_data["committee"].code,
                "role": form.cleaned_data["role"],
            })
        messages.success(request, f"Le compte de {account.get_full_name() or account.username} a été créé.")
        return redirect("account-list")
    return render(request, "governance/form.html", {
        "form": form,
        "title": "Créer un compte",
        "intro": "Créez l’identité de connexion, puis rattachez-la à un comité avec le niveau d’accès approprié.",
        "submit_label": "Créer le compte",
        "cancel_url": "/gouvernance/comptes/",
        "breadcrumb_label": "Comptes",
    })


@login_required
def account_update(request, pk):
    require_platform_admin(request.user)
    account = get_object_or_404(get_user_model(), pk=pk)
    form = AccountUpdateForm(request.POST or None, instance=account)
    if request.method == "POST" and form.is_valid():
        if account == request.user and not form.cleaned_data.get("is_active"):
            form.add_error("is_active", "Vous ne pouvez pas désactiver votre propre compte administrateur.")
        else:
            old_value = {
                "username": account.username,
                "email": account.email,
                "active": account.is_active,
            }
            with transaction.atomic():
                account = form.save()
                audit(request, "account.updated", account, {
                    "username": account.username,
                    "email": account.email,
                    "active": account.is_active,
                }, old_value)
            messages.success(request, "Le compte a été mis à jour.")
            return redirect("account-list")
    return render(request, "governance/form.html", {
        "form": form,
        "title": f"Modifier le compte — {account.get_full_name() or account.username}",
        "intro": "Modifiez l’identité, l’accès au comité ou le mot de passe. Désactiver le compte bloque immédiatement la connexion sans supprimer l’historique.",
        "submit_label": "Enregistrer le compte",
        "cancel_url": "/gouvernance/comptes/",
        "breadcrumb_label": "Comptes",
    })


@login_required
def account_delete(request, pk):
    require_platform_admin(request.user)
    account = get_object_or_404(get_user_model(), pk=pk)
    if account == request.user:
        messages.error(request, "Vous ne pouvez pas supprimer votre propre compte administrateur.")
        return redirect("account-list")
    if request.method == "POST":
        account_name = account.get_full_name() or account.username
        account_id = account.pk
        account_snapshot = {"username": account.username, "email": account.email}
        MeetingParticipant.objects.filter(user=account, external_name="").update(external_name=account_name)
        try:
            with transaction.atomic():
                account.delete()
                AuditEvent.objects.create(
                    user=request.user,
                    event_type="account.deleted",
                    object_type="User",
                    object_id=account_id,
                    old_value=account_snapshot,
                    ip_address=client_ip(request),
                )
        except ProtectedError:
            messages.error(request, "Ce compte porte encore des actions ou des éléments d’historique. Réaffectez-les ou désactivez le compte avant suppression.")
        else:
            messages.success(request, f"Le compte de {account_name} a été supprimé.")
        return redirect("account-list")
    return render(request, "governance/account_confirm_delete.html", {"account": account})


@login_required
def meeting_list(request):
    committees = Committee.objects.for_user(request.user)
    meetings = Meeting.objects.filter(committee__in=committees).select_related("committee", "created_by")
    status = request.GET.get("status", "")
    query = request.GET.get("q", "").strip()
    committee_id = request.GET.get("committee", "")
    if status:
        meetings = meetings.filter(status=status)
    if query:
        meetings = meetings.filter(Q(title__icontains=query) | Q(location__icontains=query) | Q(agenda__icontains=query))
    if committee_id:
        meetings = meetings.filter(committee_id=committee_id)
    return render(request, "governance/meeting_list.html", {"meetings": meetings, "status": status, "query": query, "committee_id": committee_id, "committees": committees, "status_choices": Meeting.Status.choices, "can_create": manageable_committees(request.user).exists()})


@login_required
def meeting_create(request):
    committees = manageable_committees(request.user)
    if not committees.exists():
        raise PermissionDenied("Vous ne pouvez créer de réunion dans aucun comité.")
    form = MeetingForm(request.POST or None, committees=committees)
    if request.method == "POST" and form.is_valid():
        meeting = form.save(commit=False)
        meeting.created_by = request.user
        meeting.save()
        audit(request, "meeting.created", meeting, {"title": meeting.title, "status": meeting.status})
        messages.success(request, "La réunion a été créée.")
        return redirect("meeting-detail", pk=meeting.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Planifier une réunion", "submit_label": "Créer la réunion"})


def _discard_import_draft(request):
    draft = request.session.pop("pv_import_draft", None)
    if draft and draft.get("stored_file") and default_storage.exists(draft["stored_file"]):
        default_storage.delete(draft["stored_file"])


def _import_meeting_initial(draft):
    return {
        "title": draft["title"],
        "starts_at": timezone.localtime(datetime.fromisoformat(draft["starts_at"])).strftime("%Y-%m-%dT%H:%M"),
        "ends_at": timezone.localtime(datetime.fromisoformat(draft["ends_at"])).strftime("%Y-%m-%dT%H:%M"),
        "location": draft["location"],
        "agenda": draft["agenda"],
        "summary": draft["summary"],
        "conclusion": draft.get("conclusion", ""),
    }


PVImportActionFormSet = formset_factory(PVImportActionForm, extra=0)


@login_required
def meeting_import_minutes(request):
    committees = manageable_committees(request.user)
    if not committees.exists():
        raise PermissionDenied("Vous ne pouvez importer de PV dans aucun comité.")

    if request.method == "GET":
        _discard_import_draft(request)
        return render(request, "governance/minutes_import_upload.html", {
            "form": PVImportUploadForm(committees=committees),
        })

    if request.POST.get("stage") == "confirm":
        draft = request.session.get("pv_import_draft")
        if not draft:
            messages.error(request, "Le brouillon d’import a expiré. Déposez à nouveau le PV.")
            return redirect("meeting-import-minutes")
        committee = get_object_or_404(committees, pk=draft["committee_id"])
        meeting_form = PVImportMeetingReviewForm(request.POST)
        action_formset = PVImportActionFormSet(request.POST, prefix="actions", form_kwargs={"committee": committee})
        if meeting_form.is_valid() and action_formset.is_valid():
            with transaction.atomic():
                meeting = Meeting.objects.create(
                    committee=committee,
                    created_by=request.user,
                    title=meeting_form.cleaned_data["title"],
                    starts_at=meeting_form.cleaned_data["starts_at"],
                    ends_at=meeting_form.cleaned_data["ends_at"],
                    location=meeting_form.cleaned_data["location"],
                    agenda=meeting_form.cleaned_data["agenda"],
                    summary=meeting_form.cleaned_data["summary"],
                    minutes_conclusion=meeting_form.cleaned_data["conclusion"],
                    status=Meeting.Status.MINUTES_DRAFT,
                )
                MinutesRevision.objects.create(
                    meeting=meeting, author=request.user, agenda=meeting.agenda,
                    summary=meeting.summary, conclusion=meeting.minutes_conclusion,
                )
                for participant in draft.get("participants", []):
                    MeetingParticipant.objects.get_or_create(
                        meeting=meeting, user_id=participant["user_id"],
                        defaults={"is_present": True, "meeting_role": participant["role"]},
                    )

                decisions = {}
                created_actions = 0
                for form in action_formset:
                    if not form.cleaned_data or not form.cleaned_data.get("selected"):
                        continue
                    decision_title = form.cleaned_data["decision_title"]
                    decision = decisions.get(decision_title)
                    if decision is None:
                        decision = Decision.objects.create(
                            committee=committee, meeting=meeting, title=decision_title,
                            description="Décision reconstituée depuis le procès-verbal importé et confirmée avant enregistrement.",
                            decision_date=timezone.localdate(meeting.starts_at), follow_up_owner=form.cleaned_data["assignee"],
                        )
                        decisions[decision_title] = decision
                    action = ActionItem.objects.create(
                        decision=decision, title=form.cleaned_data["title"],
                        assignee=form.cleaned_data["assignee"], due_date=form.cleaned_data["due_date"],
                        start_date=timezone.localdate(meeting.starts_at),
                    )
                    action.contributors.set(form.cleaned_data["contributors"])
                    created_actions += 1

                DocumentReference.objects.create(
                    committee=committee, meeting=meeting, title=f"PV importé — {meeting.title}",
                    description="Fichier source utilisé pour préparer la réunion, les décisions et les actions.",
                    category="Procès-verbal", local_file=draft["stored_file"],
                    original_name=draft["original_name"], mime_type=draft["mime_type"], size=draft["size"],
                    uploaded_by=request.user,
                )
                audit(request, "meeting.imported_from_minutes", meeting, {
                    "participants": len(draft.get("participants", [])),
                    "decisions": len(decisions), "actions": created_actions,
                })
            request.session.pop("pv_import_draft", None)
            messages.success(request, f"PV importé : {len(decisions)} décision(s) et {created_actions} action(s) créées après validation.")
            return redirect("meeting-minutes-preview", pk=meeting.pk)
        return render(request, "governance/minutes_import_review.html", {
            "meeting_form": meeting_form, "action_formset": action_formset,
            "draft": draft, "committee": committee,
        })

    upload_form = PVImportUploadForm(request.POST, request.FILES, committees=committees)
    if upload_form.is_valid():
        committee = upload_form.cleaned_data["committee"]
        upload = upload_form.cleaned_data["upload"]
        try:
            extracted = extract_minutes(upload, committee)
        except (ValueError, OSError) as error:
            upload_form.add_error("upload", str(error))
        else:
            _discard_import_draft(request)
            stored_name = default_storage.save(f"imports/{uuid4().hex}{Path(upload.name).suffix.lower()}", upload)
            extracted.update({
                "committee_id": committee.pk, "stored_file": stored_name,
                "original_name": upload.name, "mime_type": upload.content_type or "application/octet-stream",
                "size": upload.size,
            })
            request.session["pv_import_draft"] = extracted
            meeting_form = PVImportMeetingReviewForm(initial=_import_meeting_initial(extracted))
            action_initial = [{
                "selected": True, "title": item["title"], "decision_title": item["decision_title"],
                "assignee": item["assignee_id"], "contributors": item["contributor_ids"], "due_date": item["due_date"],
            } for item in extracted["actions"]]
            action_formset = PVImportActionFormSet(initial=action_initial, prefix="actions", form_kwargs={"committee": committee})
            return render(request, "governance/minutes_import_review.html", {
                "meeting_form": meeting_form, "action_formset": action_formset,
                "draft": extracted, "committee": committee,
            })
    return render(request, "governance/minutes_import_upload.html", {"form": upload_form})


@login_required
def meeting_detail(request, pk):
    meeting = get_object_or_404(Meeting.objects.select_related("committee", "created_by"), pk=pk)
    require_committee_access(request.user, meeting.committee)
    user_can_manage = can_manage(request.user, meeting.committee)
    return render(request, "governance/meeting_detail.html", {
        "meeting": meeting, "can_manage": user_can_manage,
        "decisions": meeting.decisions.select_related("follow_up_owner", "project").prefetch_related("actions"),
        "documents": meeting.documents.filter(), "projects": meeting.meeting_projects.select_related("project"),
        "participants": meeting.participants.select_related("user"),
    })


@login_required
def meeting_update(request, pk):
    meeting = get_object_or_404(Meeting.objects.select_related("committee"), pk=pk)
    require_committee_access(request.user, meeting.committee, manage=True)
    form = MeetingUpdateForm(request.POST or None, instance=meeting)
    if request.method == "POST" and form.is_valid():
        old_value = {"title": meeting.title, "starts_at": meeting.starts_at.isoformat(), "ends_at": meeting.ends_at.isoformat()}
        meeting = form.save()
        audit(request, "meeting.updated", meeting, {"title": meeting.title, "starts_at": meeting.starts_at.isoformat(), "ends_at": meeting.ends_at.isoformat()}, old_value)
        messages.success(request, "La réunion a été mise à jour.")
        return redirect("meeting-detail", pk=meeting.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Modifier la réunion", "submit_label": "Enregistrer les modifications", "meeting": meeting})


MEETING_TRANSITIONS = {
    "plan": ({Meeting.Status.DRAFT}, Meeting.Status.PLANNED, "La réunion est planifiée."),
    "hold": ({Meeting.Status.PLANNED}, Meeting.Status.HELD, "La réunion est marquée comme tenue."),
    "prepare_minutes": ({Meeting.Status.HELD}, Meeting.Status.MINUTES_DRAFT, "La préparation du PV est ouverte."),
    "submit_minutes": ({Meeting.Status.MINUTES_DRAFT, Meeting.Status.HELD}, Meeting.Status.MINUTES_REVIEW, "Le procès-verbal a été soumis à validation."),
    "approve_minutes": ({Meeting.Status.MINUTES_REVIEW}, Meeting.Status.MINUTES_APPROVED, "Le procès-verbal a été validé."),
    "return_minutes": ({Meeting.Status.MINUTES_REVIEW}, Meeting.Status.MINUTES_DRAFT, "Le procès-verbal a été renvoyé pour correction."),
    "close": ({Meeting.Status.MINUTES_APPROVED}, Meeting.Status.CLOSED, "La réunion a été clôturée."),
    "cancel": ({Meeting.Status.DRAFT, Meeting.Status.PLANNED}, Meeting.Status.CANCELLED, "La réunion a été annulée."),
}


@login_required
def meeting_transition(request, pk, transition):
    meeting = get_object_or_404(Meeting.objects.select_related("committee"), pk=pk)
    require_committee_access(request.user, meeting.committee, manage=True)
    if request.method != "POST" or transition not in MEETING_TRANSITIONS:
        raise Http404
    allowed, target, message = MEETING_TRANSITIONS[transition]
    if meeting.status not in allowed:
        messages.error(request, "Cette transition n’est pas disponible depuis le statut actuel.")
        return redirect("meeting-detail", pk=meeting.pk)
    old_status = meeting.status
    meeting.status = target
    meeting.save(update_fields=["status", "updated_at"])
    audit(request, f"meeting.{transition}", meeting, {"status": target}, {"status": old_status})
    messages.success(request, message)
    return redirect("meeting-minutes-preview" if transition in {"submit_minutes", "approve_minutes", "return_minutes"} else "meeting-detail", pk=meeting.pk)


@login_required
def meeting_projects_update(request, pk):
    meeting = get_object_or_404(Meeting.objects.select_related("committee"), pk=pk)
    require_committee_access(request.user, meeting.committee, manage=True)
    form = MeetingProjectsForm(request.POST or None, meeting=meeting)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            meeting.meeting_projects.all().delete()
            MeetingProject.objects.bulk_create([
                MeetingProject(meeting=meeting, project=project) for project in form.cleaned_data["projects"]
            ])
            audit(request, "meeting.projects_updated", meeting, {"projects": [project.pk for project in form.cleaned_data["projects"]]})
        messages.success(request, "Les projets liés à la réunion ont été mis à jour.")
        return redirect("meeting-detail", pk=meeting.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Rattacher des projets", "submit_label": "Enregistrer les liens", "meeting": meeting})


@login_required
def meeting_participant_create(request, pk):
    meeting = get_object_or_404(Meeting.objects.select_related("committee"), pk=pk)
    require_committee_access(request.user, meeting.committee, manage=True)
    form = MeetingParticipantForm(request.POST or None, committee=meeting.committee)
    if request.method == "POST" and form.is_valid():
        participant = form.save(commit=False)
        participant.meeting = meeting
        participant.save()
        audit(request, "meeting.participant_added", participant, {"user": participant.user_id, "external_name": participant.external_name, "role": participant.meeting_role})
        messages.success(request, "Le participant a été ajouté à la réunion.")
        return redirect("meeting-detail", pk=meeting.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Ajouter un participant", "submit_label": "Ajouter le participant", "meeting": meeting})


@login_required
def meeting_participant_update(request, pk):
    participant = get_object_or_404(MeetingParticipant.objects.select_related("meeting__committee"), pk=pk)
    require_committee_access(request.user, participant.meeting.committee, manage=True)
    form = MeetingParticipantForm(request.POST or None, instance=participant, committee=participant.meeting.committee)
    if request.method == "POST" and form.is_valid():
        participant = form.save()
        audit(request, "meeting.participant_updated", participant, {"user": participant.user_id, "external_name": participant.external_name, "present": participant.is_present})
        messages.success(request, "Le participant a été mis à jour.")
        return redirect("meeting-detail", pk=participant.meeting_id)
    return render(request, "governance/form.html", {"form": form, "title": "Modifier le participant", "submit_label": "Enregistrer", "meeting": participant.meeting})


@login_required
def meeting_participant_delete(request, pk):
    participant = get_object_or_404(MeetingParticipant.objects.select_related("meeting__committee"), pk=pk)
    require_committee_access(request.user, participant.meeting.committee, manage=True)
    if request.method != "POST":
        raise Http404
    meeting_id = participant.meeting_id
    audit(request, "meeting.participant_removed", participant, {"external_name": participant.external_name, "user": participant.user_id})
    participant.delete()
    messages.success(request, "Le participant a été retiré de la réunion.")
    return redirect("meeting-detail", pk=meeting_id)


@login_required
def meeting_minutes_preview(request, pk):
    meeting = get_object_or_404(Meeting.objects.select_related("committee", "created_by"), pk=pk)
    require_committee_access(request.user, meeting.committee)
    data = minutes_data(meeting)
    data["can_manage"] = can_manage(request.user, meeting.committee)
    data["can_edit_minutes"] = data["can_manage"] and meeting.status in {
        Meeting.Status.DRAFT, Meeting.Status.PLANNED, Meeting.Status.HELD, Meeting.Status.MINUTES_DRAFT,
    }
    data["revision_count"] = meeting.minutes_revisions.count()
    return render(request, "governance/minutes_preview.html", data)


@login_required
def meeting_minutes_edit(request, pk):
    meeting = get_object_or_404(Meeting.objects.select_related("committee"), pk=pk)
    require_committee_access(request.user, meeting.committee, manage=True)
    editable_statuses = {Meeting.Status.DRAFT, Meeting.Status.PLANNED, Meeting.Status.HELD, Meeting.Status.MINUTES_DRAFT}
    if meeting.status not in editable_statuses:
        messages.error(request, "Ce PV est verrouillé. Renvoyez-le en correction avant de modifier son contenu.")
        return redirect("meeting-minutes-preview", pk=meeting.pk)
    form = MinutesContentForm(request.POST or None, instance=meeting)
    if request.method == "POST" and form.is_valid():
        old_value = {
            "agenda": meeting.agenda, "summary": meeting.summary,
            "conclusion": meeting.minutes_conclusion,
        }
        meeting = form.save()
        MinutesRevision.objects.create(
            meeting=meeting, author=request.user, agenda=meeting.agenda,
            summary=meeting.summary, conclusion=meeting.minutes_conclusion,
        )
        audit(request, "meeting.minutes_content_updated", meeting, {
            "agenda": meeting.agenda, "summary": meeting.summary,
            "conclusion": meeting.minutes_conclusion,
        }, old_value)
        messages.success(request, "Le contenu du PV a été enregistré dans une nouvelle version.")
        return redirect("meeting-minutes-preview", pk=meeting.pk)
    return render(request, "governance/form.html", {
        "form": form, "title": "Modifier le contenu du PV",
        "intro": "Corrigez les parties narratives. Participants, décisions et actions restent liés à leurs fiches structurées.",
        "submit_label": "Enregistrer une nouvelle version", "meeting": meeting,
        "cancel_url": reverse("meeting-minutes-preview", args=[meeting.pk]),
    })


@login_required
def meeting_minutes_download(request, pk, file_format):
    meeting = get_object_or_404(Meeting.objects.select_related("committee", "created_by"), pk=pk)
    require_committee_access(request.user, meeting.committee)
    if file_format == "docx":
        content = generate_minutes_docx(meeting)
        content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif file_format == "pdf":
        content = generate_minutes_pdf(meeting)
        content_type = "application/pdf"
    else:
        raise PermissionDenied("Format de procès-verbal non pris en charge.")
    filename = f"PV-{meeting.committee.code.upper()}-{timezone.localtime(meeting.starts_at):%Y-%m-%d}.{file_format}"
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    audit(request, "meeting.minutes_exported", meeting, {"format": file_format})
    return response


@login_required
def meeting_minutes_submit(request, pk):
    return meeting_transition(request, pk, "submit_minutes")


@login_required
def project_list(request):
    committees = Committee.objects.for_user(request.user)
    projects = ProjectOpportunity.objects.filter(committee__in=committees).select_related("committee", "owner")
    query = request.GET.get("q", "").strip()
    filters = {name: request.GET.get(name, "") for name in ["committee", "status", "country", "funder", "owner", "deadline"]}
    if query:
        projects = projects.filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(funder__icontains=query))
    if filters["committee"]:
        projects = projects.filter(committee_id=filters["committee"])
    if filters["status"]:
        projects = projects.filter(status=filters["status"])
    if filters["country"]:
        projects = projects.filter(country__iexact=filters["country"])
    if filters["funder"]:
        projects = projects.filter(funder__iexact=filters["funder"])
    if filters["owner"]:
        projects = projects.filter(owner_id=filters["owner"])
    today = timezone.localdate()
    if filters["deadline"] == "late":
        projects = projects.filter(deadline__lt=today).exclude(status__in=[ProjectOpportunity.Status.WON, ProjectOpportunity.Status.LOST, ProjectOpportunity.Status.ARCHIVED])
    elif filters["deadline"] == "soon":
        projects = projects.filter(deadline__range=(today, today + timedelta(days=30)))
    owners = {project.owner for project in ProjectOpportunity.objects.filter(committee__in=committees).select_related("owner") if project.owner}
    return render(request, "governance/project_list.html", {
        "projects": projects, "query": query, "filters": filters, "committees": committees,
        "countries": ProjectOpportunity.objects.filter(committee__in=committees).exclude(country="").values_list("country", flat=True).distinct().order_by("country"),
        "funders": ProjectOpportunity.objects.filter(committee__in=committees).exclude(funder="").values_list("funder", flat=True).distinct().order_by("funder"),
        "owners": sorted(owners, key=lambda user: user.get_full_name() or user.username),
        "status_choices": ProjectOpportunity.Status.choices, "can_create": manageable_committees(request.user).exists(),
    })


@login_required
def project_create(request):
    committees = manageable_committees(request.user)
    if not committees.exists():
        raise PermissionDenied("Vous ne pouvez créer de projet dans aucun comité.")
    committee = None
    if request.POST.get("committee"):
        committee = committees.filter(pk=request.POST.get("committee")).first()
    form = ProjectForm(request.POST or None, committees=committees, committee=committee)
    if request.method == "POST" and form.is_valid():
        project = form.save()
        audit(request, "project.created", project, {"title": project.title, "status": project.status})
        messages.success(request, "Le projet ou l’opportunité a été créé.")
        return redirect("project-list")
    return render(request, "governance/form.html", {"form": form, "title": "Nouvelle opportunité", "submit_label": "Créer l’opportunité"})


@login_required
def project_detail(request, pk):
    project = get_object_or_404(ProjectOpportunity.objects.select_related("committee", "owner"), pk=pk)
    require_committee_access(request.user, project.committee)
    return render(request, "governance/project_detail.html", {
        "project": project, "can_manage": can_manage(request.user, project.committee),
        "meetings": project.project_meetings.select_related("meeting").order_by("-meeting__starts_at"),
        "decisions": project.decisions.select_related("meeting", "follow_up_owner"),
        "documents": project.documents.all(),
    })


@login_required
def project_update(request, pk):
    project = get_object_or_404(ProjectOpportunity.objects.select_related("committee"), pk=pk)
    require_committee_access(request.user, project.committee, manage=True)
    form = ProjectUpdateForm(request.POST or None, instance=project, committee=project.committee)
    if request.method == "POST" and form.is_valid():
        old_value = {"title": project.title, "status": project.status, "progress": project.progress}
        project = form.save()
        audit(request, "project.updated", project, {"title": project.title, "status": project.status, "progress": project.progress}, old_value)
        messages.success(request, "Le projet a été mis à jour.")
        return redirect("project-detail", pk=project.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Modifier le projet", "submit_label": "Enregistrer les modifications", "project": project})


@login_required
def decision_create(request, meeting_pk):
    meeting = get_object_or_404(Meeting.objects.select_related("committee"), pk=meeting_pk)
    require_committee_access(request.user, meeting.committee, manage=True)
    form = DecisionForm(request.POST or None, committee=meeting.committee, initial={"decision_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        decision = form.save(commit=False)
        decision.committee = meeting.committee
        decision.meeting = meeting
        decision.save()
        audit(request, "decision.created", decision, {"title": decision.title})
        messages.success(request, "La décision a été enregistrée.")
        return redirect("meeting-detail", pk=meeting.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Ajouter une décision", "submit_label": "Enregistrer la décision", "meeting": meeting})


@login_required
def decision_update(request, pk):
    decision = get_object_or_404(Decision.objects.select_related("committee", "meeting"), pk=pk)
    require_committee_access(request.user, decision.committee, manage=True)
    form = DecisionForm(request.POST or None, instance=decision, committee=decision.committee)
    if request.method == "POST" and form.is_valid():
        old_value = {"title": decision.title, "status": decision.status}
        decision = form.save()
        audit(request, "decision.updated", decision, {"title": decision.title, "status": decision.status}, old_value)
        messages.success(request, "La décision a été mise à jour.")
        return redirect("meeting-detail", pk=decision.meeting_id)
    return render(request, "governance/form.html", {"form": form, "title": "Modifier la décision", "submit_label": "Enregistrer", "meeting": decision.meeting})


@login_required
def action_list(request):
    actions, filters = filtered_actions(request)
    committees = Committee.objects.for_user(request.user)
    return render(request, "governance/action_list.html", {
        "actions": actions, "filters": filters, "status_choices": ActionItem.Status.choices,
        "today": timezone.localdate(), "committees": committees,
        "owners": {action.assignee for action in ActionItem.objects.filter(decision__committee__in=committees).select_related("assignee")},
        "projects": ProjectOpportunity.objects.filter(committee__in=committees).order_by("title"),
        "query_string": request.GET.urlencode(),
    })


@login_required
def action_create(request, decision_pk):
    decision = get_object_or_404(Decision.objects.select_related("committee", "meeting"), pk=decision_pk)
    require_committee_access(request.user, decision.committee, manage=True)
    form = ActionItemForm(request.POST or None, committee=decision.committee, initial={"start_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        action = form.save(commit=False)
        action.decision = decision
        action.save()
        form.save_m2m()
        audit(request, "action.created", action, {"title": action.title, "assignee": action.assignee_id})
        messages.success(request, "L’action a été créée et affectée.")
        return redirect("action-detail", pk=action.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Créer une action", "submit_label": "Créer et affecter", "meeting": decision.meeting})


@login_required
def action_detail(request, pk):
    action = get_object_or_404(ActionItem.objects.select_related("decision", "decision__committee", "assignee"), pk=pk)
    require_committee_access(request.user, action.decision.committee)
    can_update = request.user.is_superuser or action.assignee_id == request.user.id or action.contributors.filter(pk=request.user.pk).exists() or action.decision.committee.memberships.filter(user=request.user, is_active=True, role__in=MANAGER_ROLES).exists()
    return render(request, "governance/action_detail.html", {"action": action, "can_update": can_update, "can_manage": can_manage(request.user, action.decision.committee), "updates": action.progress_updates.select_related("author"), "documents": action.documents.all()})


@login_required
def action_edit(request, pk):
    action = get_object_or_404(ActionItem.objects.select_related("decision__committee"), pk=pk)
    require_committee_access(request.user, action.decision.committee, manage=True)
    form = ActionMetadataForm(request.POST or None, instance=action, committee=action.decision.committee)
    if request.method == "POST" and form.is_valid():
        old_value = {"title": action.title, "assignee": action.assignee_id, "due_date": str(action.due_date or "")}
        action = form.save()
        audit(request, "action.edited", action, {"title": action.title, "assignee": action.assignee_id, "due_date": str(action.due_date or "")}, old_value)
        messages.success(request, "Les paramètres de l’action ont été mis à jour.")
        return redirect("action-detail", pk=action.pk)
    return render(request, "governance/form.html", {"form": form, "title": "Modifier l’action", "submit_label": "Enregistrer", "action": action})


@login_required
def action_update(request, pk):
    action = get_object_or_404(ActionItem.objects.select_related("decision__committee"), pk=pk)
    require_committee_access(request.user, action.decision.committee)
    can_update = request.user.is_superuser or action.assignee_id == request.user.id or action.contributors.filter(pk=request.user.pk).exists() or action.decision.committee.memberships.filter(user=request.user, is_active=True, role__in=MANAGER_ROLES).exists()
    if not can_update:
        raise PermissionDenied("Vous ne pouvez pas mettre à jour cette action.")
    form = ProgressUpdateForm(request.POST or None, initial={"new_status": action.status, "new_progress": action.progress})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            update = form.save(commit=False)
            update.action, update.author = action, request.user
            update.old_status, update.old_progress = action.status, action.progress
            update.save()
            action.status, action.progress = update.new_status, update.new_progress
            action.blocking_reason = form.cleaned_data.get("blocking_reason", "") if action.status == ActionItem.Status.BLOCKED else ""
            action.last_progress_at = timezone.now()
            if action.status == ActionItem.Status.DONE:
                action.completed_at = timezone.now()
            else:
                action.completed_at = None
            action.full_clean()
            action.save()
            audit(request, "action.updated", action, {"status": action.status, "progress": action.progress}, {"status": update.old_status, "progress": update.old_progress})
        messages.success(request, "La progression de l’action a été mise à jour.")
        return redirect("action-detail", pk=action.pk)
    return render(request, "governance/form.html", {
        "form": form,
        "title": "Mettre à jour l’action",
        "intro": "Consignez un fait vérifiable, ajustez le statut et indiquez le pourcentage réellement atteint. Chaque validation est ajoutée à l’historique.",
        "submit_label": "Enregistrer la mise à jour",
        "action": action,
        "breadcrumb_label": "Actions",
        "breadcrumb_url": "/gouvernance/actions/",
    })


@login_required
def document_upload(request, meeting_pk=None, action_pk=None, project_pk=None, decision_pk=None):
    meeting = get_object_or_404(Meeting.objects.select_related("committee"), pk=meeting_pk) if meeting_pk else None
    action = get_object_or_404(ActionItem.objects.select_related("decision__committee"), pk=action_pk) if action_pk else None
    project = get_object_or_404(ProjectOpportunity.objects.select_related("committee"), pk=project_pk) if project_pk else None
    decision = get_object_or_404(Decision.objects.select_related("committee", "meeting"), pk=decision_pk) if decision_pk else None
    committee = meeting.committee if meeting else action.decision.committee if action else project.committee if project else decision.committee
    require_committee_access(request.user, committee, manage=not bool(action))
    if action and not (request.user.is_superuser or action.assignee_id == request.user.id or committee.memberships.filter(user=request.user, is_active=True, role__in=MANAGER_ROLES).exists()):
        raise PermissionDenied("Vous ne pouvez pas ajouter de preuve à cette action.")
    form = DocumentUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        reference = form.save(commit=False)
        reference.committee, reference.meeting, reference.action, reference.project, reference.decision = committee, meeting, action, project, decision
        reference.uploaded_by = request.user
        LocalDocumentProvider().store(reference, form.cleaned_data["upload"])
        reference.save()
        audit(request, "document.uploaded", reference, {"title": reference.title, "size": reference.size})
        messages.success(request, "Le document a été ajouté en toute sécurité.")
        if meeting:
            return redirect("meeting-detail", pk=meeting.pk)
        if action:
            return redirect("action-detail", pk=action.pk)
        if project:
            return redirect("project-detail", pk=project.pk)
        return redirect("meeting-detail", pk=decision.meeting_id)
    return render(request, "governance/form.html", {"form": form, "title": "Ajouter un document", "submit_label": "Déposer le document", "meeting": meeting or (decision.meeting if decision else None), "action": action, "project": project})


@login_required
def document_list(request):
    committees = Committee.objects.for_user(request.user)
    documents = DocumentReference.objects.filter(committee__in=committees).select_related("committee", "meeting", "project", "decision", "action", "uploaded_by")
    query = request.GET.get("q", "").strip()
    committee_id = request.GET.get("committee", "")
    category = request.GET.get("category", "").strip()
    context = request.GET.get("context", "")
    if query:
        documents = documents.filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(original_name__icontains=query))
    if committee_id:
        documents = documents.filter(committee_id=committee_id)
    if category:
        documents = documents.filter(category__iexact=category)
    if context in {"meeting", "project", "decision", "action"}:
        documents = documents.filter(**{f"{context}__isnull": False})
    return render(request, "governance/document_list.html", {
        "documents": documents.order_by("-uploaded_at"), "query": query, "committee_id": committee_id,
        "category": category, "context": context, "committees": committees,
        "categories": DocumentReference.objects.filter(committee__in=committees).values_list("category", flat=True).distinct().order_by("category"),
    })


@login_required
def document_download(request, pk):
    reference = get_object_or_404(DocumentReference.objects.select_related("committee"), pk=pk)
    require_committee_access(request.user, reference.committee)
    if not reference.local_file:
        raise PermissionDenied("Ce document n’est pas disponible localement.")
    audit(request, "document.downloaded", reference)
    return FileResponse(reference.local_file.open("rb"), as_attachment=True, filename=reference.original_name)


@login_required
def action_export_csv(request):
    actions, _ = filtered_actions(request)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="actions-codef.csv"'
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Comité", "Action", "Décision", "Responsable", "Échéance", "Statut", "Avancement"])
    for action in actions:
        writer.writerow([action.decision.committee.code.upper(), action.title, action.decision.title, action.assignee.get_full_name() or action.assignee.username, action.due_date or "", action.get_status_display(), f"{action.progress}%"])
    audit(request, "actions.exported", request.user, {"count": actions.count(), "format": "csv"})
    return response


@login_required
def action_export_xlsx(request):
    actions, _ = filtered_actions(request)
    content = generate_actions_xlsx(list(actions))
    response = HttpResponse(content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="actions-codef.xlsx"'
    audit(request, "actions.exported", request.user, {"count": len(actions), "format": "xlsx"})
    return response


@login_required
def action_export_pdf(request):
    actions, _ = filtered_actions(request)
    content = generate_actions_pdf(list(actions))
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="actions-codef.pdf"'
    audit(request, "actions.exported", request.user, {"count": len(actions), "format": "pdf"})
    return response


@login_required
def global_search(request):
    query = request.GET.get("q", "").strip()
    committees = Committee.objects.for_user(request.user)
    context = {"query": query, "meetings": [], "projects": [], "decisions": [], "actions": [], "documents": []}
    if query:
        context.update({
            "meetings": Meeting.objects.filter(committee__in=committees).filter(Q(title__icontains=query) | Q(agenda__icontains=query) | Q(summary__icontains=query))[:10],
            "projects": ProjectOpportunity.objects.filter(committee__in=committees).filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(funder__icontains=query))[:10],
            "decisions": Decision.objects.filter(committee__in=committees).filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(expected_result__icontains=query))[:10],
            "actions": ActionItem.objects.filter(decision__committee__in=committees).filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(blocking_reason__icontains=query))[:10],
            "documents": DocumentReference.objects.filter(committee__in=committees).filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(original_name__icontains=query))[:10],
        })
    context["result_count"] = sum(len(context[key]) for key in ["meetings", "projects", "decisions", "actions", "documents"])
    return render(request, "governance/search.html", context)
