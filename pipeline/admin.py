from django.contrib import admin

from .models import (
    AgentIdentity,
    Event,
    Gate,
    Notification,
    NotificationPreference,
    Project,
    ProjectParticipant,
    ProjectStage,
    StageDefinition,
    StageTransition,
    Subscription,
)


class ParticipantInline(admin.TabularInline):
    model = ProjectParticipant
    extra = 0


class StageInline(admin.TabularInline):
    model = ProjectStage
    extra = 0


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("code", "product", "current_phase", "health", "owner_org", "created_at")
    list_filter = ("current_phase", "health")
    search_fields = ("code", "product__title")
    inlines = [ParticipantInline, StageInline]


@admin.register(StageDefinition)
class StageDefinitionAdmin(admin.ModelAdmin):
    list_display = ("key", "order", "default_owner_role", "target_duration_days", "has_gate")
    ordering = ("order",)


@admin.register(ProjectStage)
class ProjectStageAdmin(admin.ModelAdmin):
    list_display = ("project", "key", "status", "owner", "sla_due_at", "is_overdue")
    list_filter = ("key", "status")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("verb", "project", "actor_label", "visibility", "fanned_out", "created_at")
    list_filter = ("verb", "visibility", "fanned_out")
    search_fields = ("summary",)


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("recipient", "event", "state", "channel", "created_at")
    list_filter = ("state", "channel")


admin.site.register(ProjectParticipant)
admin.site.register(StageTransition)
admin.site.register(Gate)
admin.site.register(AgentIdentity)
admin.site.register(Subscription)
admin.site.register(NotificationPreference)
