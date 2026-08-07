from apps.governance.models import Committee, Notification


def navigation_context(request):
    if not request.user.is_authenticated:
        return {}
    memberships = request.user.committee_memberships.filter(is_active=True).select_related("committee")
    active_membership = memberships.first()
    accessible_committees = (
        list(Committee.objects.filter(is_active=True))
        if request.user.is_superuser
        else [membership.committee for membership in memberships]
    )
    return {
        "accessible_committees": accessible_committees,
        "can_administer": request.user.is_superuser or memberships.filter(role__in=["platform_admin", "secretary"]).exists(),
        "current_membership_role": (
            "Administrateur de la plateforme"
            if request.user.is_superuser
            else active_membership.get_role_display() if active_membership else "Sans comité actif"
        ),
        "unread_notifications": Notification.objects.filter(recipient=request.user, read_at__isnull=True).count(),
        "recent_notifications": Notification.objects.filter(recipient=request.user)[:5],
    }
