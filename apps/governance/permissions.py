from django.core.exceptions import PermissionDenied

from .models import CommitteeMembership


MANAGER_ROLES = {CommitteeMembership.Role.PLATFORM_ADMIN, CommitteeMembership.Role.SECRETARY}


def require_committee_access(user, committee, *, manage=False):
    if user.is_superuser:
        return
    membership = CommitteeMembership.objects.filter(committee=committee, user=user, is_active=True).first()
    if not membership or (manage and membership.role not in MANAGER_ROLES):
        raise PermissionDenied("Vous n’avez pas accès à ce comité.")

