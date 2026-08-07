from django.contrib import admin

from .models import (
    ActionItem, AuditEvent, Committee, CommitteeMembership, Decision,
    DocumentReference, Meeting, MeetingParticipant, ProgressUpdate,
    ProjectOpportunity,
)


@admin.register(Committee)
class CommitteeAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_active", "updated_at")
    search_fields = ("name", "code")
    list_filter = ("is_active",)


@admin.register(CommitteeMembership)
class CommitteeMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "committee", "role", "is_active")
    list_filter = ("role", "is_active", "committee")


admin.site.register([Meeting, MeetingParticipant, ProjectOpportunity, Decision, ActionItem, ProgressUpdate, DocumentReference, AuditEvent])
admin.site.site_header = "Administration technique — Gouvernance"
