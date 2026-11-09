from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import (
    User,
    Company,
    Deal,
    Proposal,
    ProposalItem,
    Project,
    ProjectTask,
    Payment,
    Event,
    Client,
    Ticket,
)


@admin.register(User)
class CRMUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("CRM", {"fields": ("name", "role")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("CRM", {"fields": ("email", "name", "role")}),)
    list_display = ("email", "name", "role", "is_active")


# Read-only inspection prevents admin edits from bypassing the business workflow.
class InspectAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (
    Company,
    Deal,
    Proposal,
    ProposalItem,
    Project,
    ProjectTask,
    Payment,
    Event,
    Client,
    Ticket,
):
    admin.site.register(model, InspectAdmin)
