from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import JsonResponse
from django.db import connection
from django.conf import settings
from django.shortcuts import render
from django.utils import timezone

from apps.governance.models import ActionItem, Committee, Decision, DocumentReference, Meeting, ProjectOpportunity


def health(request):
    return JsonResponse({"status": "ok", "service": "governance", "version": settings.APP_VERSION})


def readiness(request):
    try:
        Committee.objects.exists()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})


def metrics(request):
    if not request.user.is_authenticated or not request.user.is_superuser:
        return JsonResponse({"detail": "forbidden"}, status=403)
    from apps.governance.models import ActionItem, Meeting, Notification
    return JsonResponse({
        "version": settings.APP_VERSION,
        "database": connection.vendor,
        "meetings": Meeting.objects.count(),
        "open_actions": ActionItem.objects.exclude(status__in=[ActionItem.Status.DONE, ActionItem.Status.CANCELLED]).count(),
        "unread_notifications": Notification.objects.filter(read_at__isnull=True).count(),
    })


@login_required
def dashboard(request):
    committees = Committee.objects.for_user(request.user)
    meetings = Meeting.objects.filter(committee__in=committees)
    actions = ActionItem.objects.filter(decision__committee__in=committees)
    projects = ProjectOpportunity.objects.filter(committee__in=committees)
    decisions = Decision.objects.filter(committee__in=committees)
    documents = DocumentReference.objects.filter(committee__in=committees)
    filters = {name: request.GET.get(name, "") for name in ["committee", "period", "project", "owner", "country", "status"]}
    if filters["committee"]:
        meetings = meetings.filter(committee_id=filters["committee"])
        actions = actions.filter(decision__committee_id=filters["committee"])
        projects = projects.filter(committee_id=filters["committee"])
        decisions = decisions.filter(committee_id=filters["committee"])
        documents = documents.filter(committee_id=filters["committee"])
    if filters["project"]:
        actions = actions.filter(decision__project_id=filters["project"])
        decisions = decisions.filter(project_id=filters["project"])
        projects = projects.filter(pk=filters["project"])
    if filters["owner"]:
        actions = actions.filter(assignee_id=filters["owner"])
        decisions = decisions.filter(follow_up_owner_id=filters["owner"])
        projects = projects.filter(owner_id=filters["owner"])
    if filters["country"]:
        projects = projects.filter(country__iexact=filters["country"])
        decisions = decisions.filter(project__country__iexact=filters["country"])
        actions = actions.filter(decision__project__country__iexact=filters["country"])
    if filters["status"]:
        actions = actions.filter(status=filters["status"])
    if filters["period"] in {"30", "90", "365"}:
        since = timezone.now() - timedelta(days=int(filters["period"]))
        meetings = meetings.filter(starts_at__gte=since)
        decisions = decisions.filter(created_at__gte=since)
        actions = actions.filter(created_at__gte=since)
        projects = projects.filter(created_at__gte=since)
        documents = documents.filter(uploaded_at__gte=since)
    now = timezone.now()
    today = timezone.localdate()
    open_actions = actions.exclude(status__in=[ActionItem.Status.DONE, ActionItem.Status.CANCELLED])
    decision_labels = dict(Decision.Status.choices)
    project_labels = dict(ProjectOpportunity.Status.choices)
    decision_statuses = [{"label": decision_labels[item["status"]], "total": item["total"]} for item in decisions.values("status").annotate(total=Count("id")).order_by("status")]
    project_statuses = [{"label": project_labels[item["status"]], "total": item["total"]} for item in projects.values("status").annotate(total=Count("id")).order_by("status")]
    context = {
        "committees": committees,
        "filters": filters,
        "next_meeting": meetings.filter(starts_at__gte=now).order_by("starts_at").first(),
        "next_meetings": meetings.filter(starts_at__gte=now).order_by("starts_at")[:4],
        "recent_meetings": meetings.filter(starts_at__lt=now).order_by("-starts_at")[:4],
        "open_decisions": decisions.exclude(status__in=[Decision.Status.CLOSED, Decision.Status.CANCELLED]).count(),
        "decision_statuses": decision_statuses,
        "late_actions": open_actions.filter(due_date__lt=today).count(),
        "blocked_actions": actions.filter(status="blocked").count(),
        "todo_actions": actions.filter(status=ActionItem.Status.TODO).count(),
        "progress_actions": actions.filter(status=ActionItem.Status.IN_PROGRESS).count(),
        "soon_actions": open_actions.filter(due_date__range=(today, today + timedelta(days=14))).count(),
        "my_actions": actions.filter(assignee=request.user).exclude(status__in=["done", "cancelled"]).order_by("due_date")[:5],
        "project_statuses": project_statuses,
        "funder_deadlines": projects.filter(deadline__gte=today).order_by("deadline")[:5],
        "recent_documents": documents.select_related("committee", "uploaded_by").order_by("-uploaded_at")[:5],
        "projects_filter": ProjectOpportunity.objects.filter(committee__in=committees).order_by("title"),
        "owners_filter": {item.owner for item in ProjectOpportunity.objects.filter(committee__in=committees).select_related("owner") if item.owner} | {item.assignee for item in ActionItem.objects.filter(decision__committee__in=committees).select_related("assignee")},
        "countries_filter": ProjectOpportunity.objects.filter(committee__in=committees).exclude(country="").values_list("country", flat=True).distinct().order_by("country"),
        "action_status_choices": ActionItem.Status.choices,
    }
    return render(request, "core/dashboard.html", context)
